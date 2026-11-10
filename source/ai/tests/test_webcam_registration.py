import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from ai.config import Settings
from ai.core.frame_buffer import FramePacket, LatestFrameBuffer
from ai.database.database import Database
from ai.database.models import WebcamRegistrationRequest
from ai.recognition.face_database import FaceDatabase, SQLiteEmbeddingStore
from ai.recognition.face_registration import FaceRegistration
from ai.recognition.webcam_registration import (
    EnrollmentConflict,
    EnrollmentNotFound,
    WebcamRegistration,
)
from tests.test_face_library import FakeFaceDetector


class TestStream:
    __test__ = False

    def __init__(self, level=100):
        self.buffer = LatestFrameBuffer()
        self.level = level
        self.online = True
        self.session = 1
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        sequence = 0
        while not self._stop.is_set():
            sequence += 1
            image = np.full((100, 100, 3), self.level + sequence % 20, dtype=np.uint8)
            self.buffer.publish(FramePacket(sequence, self.session, time.monotonic(),
                                             time.time(), image))
            self._stop.wait(0.005)

    def status(self):
        return {"online": self.online}

    def stop(self):
        self._stop.set()
        self._thread.join(1)


def wait_finished(enrollment, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = enrollment.status()
        if status["state"] in {"completed", "failed", "cancelled"}:
            return status
        time.sleep(0.005)
    raise AssertionError("Enrollment did not finish")


@pytest.fixture
def enrollment(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path, webcam_registration_countdown=0.01,
                   webcam_registration_interval=0.02, webcam_registration_timeout=0.4,
                   webcam_registration_min_face_size=20)
    db = Database(tmp_path / "test.sqlite3")
    gallery = FaceDatabase(SQLiteEmbeddingStore(db), cfg.face_model)
    registration = FaceRegistration(cfg, db, FakeFaceDetector(), gallery)
    stream = TestStream()
    enrollment = WebcamRegistration(cfg, stream, registration)
    try:
        yield enrollment, db
    finally:
        enrollment.stop()
        stream.stop()


def test_webcam_captures_distinct_samples_and_refreshes_known_gallery(enrollment):
    job, db = enrollment
    job.start(WebcamRegistrationRequest(name="Demo", student_code="TEST001", samples=3))
    status = wait_finished(job)
    assert status["state"] == "completed", status
    assert status["captured"] == status["result"]["valid_faces"] == 3
    assert db.persons()[0]["photo_count"] == 3
    vector = np.zeros(512, np.float32)
    vector[0] = 1
    assert job.registration.gallery.match(vector, 0.45)["name"] == "Demo"
    with pytest.raises(EnrollmentConflict):
        job.start(WebcamRegistrationRequest(name="Other", student_code="TEST001"))


def test_multiple_faces_timeout_leaves_database_and_library_unchanged(enrollment):
    job, db = enrollment
    job.stream.level = 200
    job.start(WebcamRegistrationRequest(name="Demo", student_code="TEST001", samples=3))
    status = wait_finished(job)
    assert status["state"] == "failed"
    assert status["captured"] == 0
    assert db.persons() == []
    assert not list(job.settings.data_dir.rglob("*.jpg"))


def test_cancel_and_conflicting_jobs_do_not_persist_photos(enrollment):
    job, db = enrollment
    job.stream.level = 0
    request = WebcamRegistrationRequest(name="Demo", student_code="TEST001")
    job.start(request)
    with pytest.raises(EnrollmentConflict):
        job.start(request)
    assert job.cancel()
    assert wait_finished(job)["state"] == "cancelled"
    assert db.persons() == []


def test_camera_disconnect_aborts_pending_registration(enrollment):
    job, db = enrollment
    job.start(WebcamRegistrationRequest(name="Demo", student_code="TEST001"))
    job.stream.online = False
    assert wait_finished(job)["state"] == "failed"
    assert db.persons() == []


def test_rtsp_reuses_existing_buffer_and_rejects_wrong_room(enrollment):
    job, db = enrollment
    job.settings.camera_mode = "rtsp"
    request = WebcamRegistrationRequest(name="Synthetic", student_code="PI001", samples=3)
    with pytest.raises(EnrollmentConflict):
        job.start(request, allow_rtsp=True, room_id="room2")
    job.start(request, allow_rtsp=True, room_id="room1")
    assert wait_finished(job)["state"] == "completed"
    assert db.persons()[0]["photo_count"] == 3


@pytest.mark.parametrize("pad", [None, {"status": "spoof"}, {"status": "inconclusive"}])
def test_camera_never_saves_rejected_liveness(enrollment, pad):
    job, db = enrollment
    detector = job.registration.detector
    job.registration.detector = SimpleNamespace(detect=lambda frame: [
        replace(face, embedding=None, liveness=pad) for face in detector.detect(frame)])
    job.start(WebcamRegistrationRequest(name="Synthetic", student_code="NO_PAD", samples=3))
    status = wait_finished(job)
    assert status["state"] == "failed" and status["captured"] == 0
    assert db.persons() == [] and not list(job.settings.data_dir.rglob("*.jpg"))


def test_stale_job_id_cannot_cancel_current_capture(enrollment):
    job, db = enrollment
    job.stream.level = 0
    current = job.start(WebcamRegistrationRequest(name="Synthetic", student_code="TEST_NEW"))
    with pytest.raises(EnrollmentNotFound):
        job.cancel("f"*32)
    assert job.status()["job_id"] == current["job_id"]
    assert job.cancel(current["job_id"])
    assert wait_finished(job)["state"] == "cancelled"
    assert db.persons() == []


def test_camera_reconnect_during_capture_discards_pending_samples(enrollment):
    job, db = enrollment
    job.settings.webcam_registration_interval = 0.1
    job.start(WebcamRegistrationRequest(name="Synthetic", student_code="SESSION_TEST"))
    deadline = time.monotonic() + 1
    while job.status()["captured"] < 1 and time.monotonic() < deadline:
        time.sleep(0.005)
    assert job.status()["captured"] == 1
    job.stream.session += 1
    assert wait_finished(job)["state"] == "failed"
    assert db.persons() == []


def test_existing_person_without_templates_is_not_overwritten(enrollment):
    job, db = enrollment
    person = db.create_person("Existing", "KEEP1")
    with pytest.raises(EnrollmentConflict):
        job.start(WebcamRegistrationRequest(name="New name", student_code="KEEP1"))
    assert db.person(person["id"])["name"] == "Existing"
