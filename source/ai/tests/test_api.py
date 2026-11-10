import time

import pytest
from fastapi.testclient import TestClient

from ai.api.app import create_app
from ai.config import Settings
from ai.core.service import ServiceRuntime
from tests.test_face_library import FakeFaceDetector, image_bytes
from tests.test_webcam_registration import TestStream, wait_finished


@pytest.fixture
def client(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path, debug_view=False)
    service = ServiceRuntime(
        cfg, start_camera=False, load_models=False, face_detector=FakeFaceDetector()
    )
    with TestClient(create_app(cfg, service), client=("127.0.0.1", 50000)) as client:
        yield client


def test_person_crud_and_duplicate_code(client):
    body = {"name": "Demo", "student_code": "SV001"}
    response = client.post("/api/persons", json=body)
    assert response.status_code == 201
    person_id = response.json()["id"]
    assert client.post("/api/persons", json=body).status_code == 409
    assert len(client.get("/api/persons").json()) == 1
    assert client.put(f"/api/persons/{person_id}", json={"name": "Updated"}).status_code == 200
    assert client.get(f"/api/persons/{person_id}").json()["name"] == "Updated"
    assert client.delete(f"/api/persons/{person_id}").status_code == 200
    assert client.get(f"/api/persons/{person_id}").status_code == 404


def test_registration_rejection_and_person_deletion_removes_biometrics(client):
    photos = [("photos", (f"{i}.png", image_bytes(100), "image/png")) for i in range(3)]
    response = client.post(
        "/api/faces/register", data={"name": "Demo", "student_code": "SV001"}, files=photos
    )
    assert response.status_code == 200, response.text
    person_id = response.json()["person_id"]
    assert client.get("/api/persons").json()[0]["photo_count"] == 3
    assert client.delete(f"/api/persons/{person_id}").status_code == 200
    assert not list(client.app.state.runtime.settings.data_dir.rglob("*.jpg"))
    bad = client.post(
        "/api/faces/register", data={"name": "Demo", "student_code": "../escape"}, files=photos
    )
    assert bad.status_code == 422
    no_faces = client.post(
        "/api/faces/register",
        data={"name": "Demo", "student_code": "SV002"},
        files=[("photos", (f"{i}.png", image_bytes(0), "image/png")) for i in range(3)],
    )
    assert no_faces.status_code == 422
    assert no_faces.json()["rejected"][0]["reason"] == "no_face"


def test_status_results_events_and_metadata_only_websocket(client):
    assert client.get("/api/ai/status").json()["status"] == "degraded"
    assert client.get("/api/ai/results").json()["people_count"] == 0
    assert client.get("/api/events").json() == {"events": [], "face_events": []}
    assert client.delete("/api/events").status_code == 200
    with client.websocket_connect("/ws/ai") as websocket:
        started = time.monotonic()
        first, second = websocket.receive_json(), websocket.receive_json()
        assert first["room_id"] == second["room_id"] == "room1"
        assert isinstance(first["people"], list)
        assert "image" not in first and "frame" not in first
        assert time.monotonic() - started >= 0.15


def test_database_startup_failure_keeps_status_and_results_available(tmp_path):
    invalid_dir = tmp_path / "not-a-directory"
    invalid_dir.write_text("file", encoding="utf-8")
    cfg = Settings(_env_file=None, data_dir=invalid_dir, enable_face_recognition=False)
    service = ServiceRuntime(cfg, start_camera=False, load_models=False)
    with TestClient(create_app(cfg, service)) as client:
        assert client.get("/api/persons").status_code == 503
        assert client.get("/api/ai/results").status_code == 200
        assert client.get("/api/ai/status").json()["database_available"] is False


def test_local_dashboard_and_its_video_configuration_are_served(client):
    page = client.get("/dashboard")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert 'id="camera-video"' in page.text and 'id="overlay"' in page.text
    assert client.get("/dashboard/assets/dashboard.js").status_code == 200
    assert client.get("/dashboard/assets/vendor/mediamtx-reader.js").status_code == 200
    config = client.get("/api/dashboard/config").json()
    assert config["metadata_path"] == "/ws/ai"
    assert config["whep_url"] == client.app.state.runtime.settings.dashboard_whep_url


def test_webcam_enrollment_api_uses_shared_buffer_and_prevents_accidental_replacement(client):
    service = client.app.state.runtime
    stream = TestStream()
    job = service.webcam_registration
    job.stream = stream
    service.settings.webcam_registration_countdown = 0.01
    service.settings.webcam_registration_interval = 0.02
    service.settings.webcam_registration_timeout = 2
    service.settings.webcam_registration_min_face_size = 20
    try:
        body = {"name": "Demo", "student_code": "TEST001", "samples": 3}
        response = client.post("/api/faces/register-webcam", json=body)
        assert response.status_code == 202, response.text
        assert wait_finished(job)["state"] == "completed"
        assert client.get("/api/faces/webcam/status").json()["result"]["valid_faces"] == 3
        assert client.get("/api/persons").json()[0]["photo_count"] == 3
        assert client.post("/api/faces/register-webcam", json=body).status_code == 409
    finally:
        stream.stop()


def test_pi_camera_enrollment_is_room_bound_and_job_scoped(client):
    service = client.app.state.runtime
    service.settings.camera_mode = "rtsp"
    service.settings.rtsp_url = "rtsp://127.0.0.1:8554/test"
    service.settings.webcam_registration_countdown = 0.01
    service.settings.webcam_registration_interval = 0.02
    service.settings.webcam_registration_timeout = 2
    service.settings.webcam_registration_min_face_size = 20
    stream = TestStream()
    service.webcam_registration.stream = stream
    body = {"room_id": "room1", "name": "Synthetic Pi", "student_code": "PI001", "samples": 3}
    try:
        assert (
            client.post("/api/faces/register-camera", json=dict(body, room_id="room2")).status_code
            == 409
        )
        response = client.post("/api/faces/register-camera", json=body)
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        assert len(job_id) == 32
        assert wait_finished(service.webcam_registration)["state"] == "completed"
        state = client.get(
            "/api/faces/camera/status", params={"room_id": "room1", "job_id": job_id}
        )
        assert state.json()["result"]["valid_faces"] == 3
        assert (
            client.get(
                "/api/faces/camera/status", params={"room_id": "room1", "job_id": "f" * 32}
            ).status_code
            == 404
        )
        assert (
            client.delete(
                "/api/faces/camera", params={"room_id": "room1", "job_id": "f" * 32}
            ).status_code
            == 404
        )
        assert client.post("/api/faces/register-camera", json=body).status_code == 409
        assert (
            client.post(
                "/api/faces/register-camera", json=dict(body, replace_existing=True)
            ).status_code
            == 422
        )
    finally:
        stream.stop()


def test_new_capture_api_must_be_called_from_local_dashboard(client):
    remote = TestClient(client.app, client=("192.0.2.1", 50000))
    response = remote.post(
        "/api/faces/register-camera",
        json={"room_id": "room1", "name": "Synthetic", "student_code": "TEST1"},
    )
    assert response.status_code == 403
