"""Enrollment proxy checks use ASGI and synthetic responses, never the real AI/camera."""
import io
import json
import urllib.error

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend import config
from backend.routes_faces import router
from backend.services import face_enrollment_service as service
from backend.services import room_service

JOB = "a" * 32


def state(**changes):
    return dict({"room_id": "room1", "job_id": JOB, "state": "capturing", "captured": 1,
                 "target_samples": 5, "message": "Synthetic", "hint": "sample_accepted",
                 "liveness": "live", "name": "Private name", "student_code": "PRIVATE",
                 "embedding": [1, 2], "photos": ["private"]}, **changes)


@pytest.fixture
def endpoint(monkeypatch):
    app = FastAPI()
    user = {"role": "admin", "username": "synthetic"}

    @app.middleware("http")
    async def identity(request: Request, call_next):
        request.state.user = user
        return await call_next(request)

    app.include_router(router)
    monkeypatch.setattr(config, "MOCK_MODE", False)
    monkeypatch.setattr(config, "AI_SERVICE_URL", "http://ai.invalid")
    monkeypatch.setattr(room_service, "get_room", lambda key: {"id": key} if key == "room1" else None)
    calls = []

    def exchange(*args):
        calls.append(args)
        return state()

    monkeypatch.setattr(service, "exchange", exchange)
    with TestClient(app) as client:
        yield client, user, calls


def test_admin_starts_five_samples_via_backend_and_metadata_is_redacted(endpoint):
    client, _, calls = endpoint
    response = client.post("/api/rooms/room1/face-enrollments", json={
        "name": " Synthetic ", "student_code": " CODE1 "})
    assert response.status_code == 202
    assert calls == [("POST", "/api/faces/register-camera", {
        "room_id": "room1", "name": "Synthetic", "student_code": "CODE1", "samples": 5})]
    assert not {"name", "student_code", "photos", "embedding"} & response.json().keys()


@pytest.mark.parametrize("role", ["viewer", "controller"])
def test_iot_role_does_not_grant_enrollment_permission(endpoint, role):
    client, user, calls = endpoint
    user["role"] = role
    assert client.post("/api/rooms/room1/face-enrollments", json={"name": "Demo", "student_code": "A1"}).status_code == 403
    assert client.get(f"/api/rooms/room1/face-enrollments/{JOB}").status_code == 403
    assert client.delete(f"/api/rooms/room1/face-enrollments/{JOB}").status_code == 403
    assert calls == []


def test_mock_mode_never_calls_real_ai(endpoint, monkeypatch):
    client, _, calls = endpoint
    monkeypatch.setattr(config, "MOCK_MODE", True)
    assert client.post("/api/rooms/room1/face-enrollments", json={"name": "Demo", "student_code": "A1"}).status_code == 503
    assert calls == []


@pytest.mark.parametrize("body", [{"name": "   ", "student_code": "A1"},
                                  {"name": "Demo", "student_code": "../other"},
                                  {"name": "Demo", "student_code": "A1", "replace_existing": True},
                                  {"name": "Demo", "student_code": "A1", "samples": 1}])
def test_bad_input_or_replacement_cannot_reach_ai(endpoint, body):
    client, _, calls = endpoint
    assert client.post("/api/rooms/room1/face-enrollments", json=body).status_code == 422
    assert calls == []


def test_status_and_cancel_use_exact_room_and_job_id(endpoint):
    client, _, calls = endpoint
    assert client.get(f"/api/rooms/room1/face-enrollments/{JOB}").status_code == 200
    assert client.delete(f"/api/rooms/room1/face-enrollments/{JOB}").status_code == 200
    assert calls[0] == ("GET", f"/api/faces/camera/status?room_id=room1&job_id={JOB}")
    assert calls[1] == ("DELETE", f"/api/faces/camera?room_id=room1&job_id={JOB}")
    assert client.get(f"/api/rooms/missing/face-enrollments/{JOB}").status_code == 404
    assert client.delete("/api/rooms/room1/face-enrollments/not-a-job").status_code == 422


@pytest.mark.parametrize("payload", [state(room_id="room2"), state(job_id="b"*32),
                                     state(state="completed", result={"success": False}),
                                     state(state="completed", result={"success": True, "valid_faces": 2})])
def test_mismatched_or_unconfirmed_ai_result_is_not_reported_as_success(payload):
    with pytest.raises(HTTPException) as error:
        service.public_state(payload, "room1", JOB)
    assert error.value.status_code == 503


def test_main_app_requires_login_before_enrollment(monkeypatch):
    from backend import auth
    from backend.main import app

    monkeypatch.setattr(auth, "session_user", lambda token: None)
    # No lifespan is entered, so this cannot start MQTT or seed a database.
    client = TestClient(app)
    assert client.post("/api/rooms/room1/face-enrollments", json={"name": "Demo", "student_code": "A1"}).status_code == 401


def test_proxy_timeout_and_ai_conflict_have_safe_errors(monkeypatch):
    monkeypatch.setattr(config, "AI_SERVICE_URL", "http://ai.invalid")

    def timeout(*args, **kwargs):
        raise TimeoutError("upstream details must not be shown")

    monkeypatch.setattr(service.urllib.request, "urlopen", timeout)
    with pytest.raises(HTTPException) as error:
        service.exchange("POST", "/api/faces/register-camera", {})
    assert error.value.status_code == 503 and "upstream" not in error.value.detail

    def conflict(*args, **kwargs):
        raise urllib.error.HTTPError("http://ai.invalid", 409, "conflict", {},
                                     io.BytesIO(json.dumps({"detail": "Mã đã tồn tại"}).encode()))

    monkeypatch.setattr(service.urllib.request, "urlopen", conflict)
    with pytest.raises(HTTPException) as error:
        service.exchange("POST", "/api/faces/register-camera", {})
    assert error.value.status_code == 409
