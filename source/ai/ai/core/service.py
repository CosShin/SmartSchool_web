"""Own the single-room runtime; models and database are initialized once at startup."""

import logging
import time

from ai.config import Settings
from ai.core.ai_pipeline import CameraWorker
from ai.database.database import Database
from ai.events.event_manager import EventManager
from ai.recognition.face_database import FaceDatabase, SQLiteEmbeddingStore
from ai.recognition.face_detector import FaceDetector
from ai.recognition.face_recognizer import FaceRecognizer
from ai.recognition.face_registration import FaceRegistration
from ai.recognition.liveness import verified_identity
from ai.recognition.webcam_registration import WebcamRegistration

log = logging.getLogger(__name__)


class EmptyStore:
    def embedding_rows(self, model):
        return []


class ServiceRuntime:
    def __init__(
        self,
        settings: Settings,
        *,
        start_camera: bool = True,
        load_models: bool = True,
        face_detector=None,
    ) -> None:
        self.settings = settings
        self.start_camera = start_camera
        self.load_models = load_models
        self.database: Database | None = None
        self.database_error: str | None = None
        self.worker = CameraWorker(settings)
        self.face_detector = face_detector
        self.gallery = None
        self.registration = None
        self.events = None
        self.webcam_registration = None
        self._started = False

    def start(self):
        if self._started:
            return self
        self._started = True
        try:
            self.database = Database(self.settings.data_dir / "classroom.sqlite3")
        except Exception as exc:
            self.database_error = type(exc).__name__
            log.exception("Database unavailable; inference will continue without persistence")
        store = SQLiteEmbeddingStore(self.database) if self.database else EmptyStore()
        self.gallery = FaceDatabase(store, self.settings.face_model)
        try:
            self.gallery.refresh()
        except Exception as exc:
            self.database_error = type(exc).__name__
            log.exception("Face database load failed; continuing with an empty gallery")
        if self.settings.enable_face_recognition and self.load_models and not self.face_detector:
            try:
                self.face_detector = FaceDetector(self.settings)
            except Exception as exc:
                self.worker.pipeline.face_status = "error"
                self.worker.pipeline.face_error = (
                    f"Face initialization failed: {type(exc).__name__}"
                )
                log.exception("InsightFace unavailable; person detection will continue")
        if self.face_detector and self.settings.enable_face_recognition:
            self.worker.pipeline.face_recognizer = FaceRecognizer(
                self.face_detector, self.gallery, self.settings.face_match_threshold
            )
            self.worker.pipeline.face_status = "running"
        if self.database:
            self.registration = FaceRegistration(
                self.settings, self.database, self.face_detector, self.gallery
            )
            self.webcam_registration = WebcamRegistration(
                self.settings, self.worker.stream, self.registration
            )
        self.events = EventManager(self.settings, self.database)
        self.worker.event_manager = self.events
        if self.start_camera:
            self.worker.start()
        else:
            self.worker.results.publish(self.worker.pipeline.result(self.worker.stream.status()))
        return self

    def stop(self):
        if self.webcam_registration:
            self.webcam_registration.stop()
        self.worker.stop()

    def results(self):
        # Face identity changes/deletions invalidate cached labels at the API boundary too.
        result = (
            self.worker.results.latest()
            if self.start_camera
            else self.worker.pipeline.result(self.worker.stream.status())
        )
        if not result:
            result = self.worker.pipeline.result(self.worker.stream.status())
        if result.get("face_library_generation") != self.gallery.generation:
            for person in result["people"]:
                person["face"] = {
                    "detected": False,
                    "name": None,
                    "person_id": None,
                    "similarity": None,
                    "status": "not_processed",
                }
            result.update(
                recognized_count=0, unknown_count=0, unrecognized_count=result["people_count"]
            )
        now = time.time()
        age = max(0, now - result["timestamp"])
        result["people"] = [
            person
            for person in result["people"]
            if person["seconds_since_seen"] + age < self.settings.track_timeout_seconds
        ]
        for person in result["people"]:
            person["seconds_since_seen"] += age
            face = person["face"]
            expires_at = face.get("identity_expires_at")
            identity_valid = (
                face["status"] == "known" and expires_at is not None and now < expires_at
            )
            matched_at = face.get("matched_at")
            fresh = matched_at is not None and now - matched_at < self.settings.face_cache_seconds
            if not fresh:
                if identity_valid:
                    face.update(
                        detected=False,
                        bbox=None,
                        similarity=None,
                        identity_state="held",
                        matched_at=None,
                        frame_sequence=None,
                    )
                else:
                    person["face"] = {
                        "detected": False,
                        "name": None,
                        "person_id": None,
                        "similarity": None,
                        "status": "not_detected",
                    }
            elif face["status"] == "known" and expires_at is not None and not identity_valid:
                face.update(
                    status="unknown",
                    name="Unknown",
                    person_id=None,
                    student_code=None,
                    identity_state="unknown",
                )
        result["people_count"] = len(result["people"])
        result["recognized_count"] = sum(
            verified_identity(p["face"], now, self.settings.face_cache_seconds)
            and p.get("observed") is True
            for p in result["people"]
        )
        result["unknown_count"] = sum(p["face"]["status"] == "unknown" for p in result["people"])
        result["unrecognized_count"] = (
            result["people_count"] - result["recognized_count"] - result["unknown_count"]
        )
        result["timestamp"] = now
        result["metadata_age_seconds"] = (
            round(max(0, now - result["frame_timestamp"]), 3) if result["frame_timestamp"] else None
        )
        # Camera status is live even if an inference call is slow or waiting on a library lock.
        result["camera"] = self.worker.stream.status()
        result["safety"] = self.worker.pipeline.safety.result(
            result["camera"].get("online") is True
        )
        result["database"] = {
            "available": self.database is not None,
            "error": self.database_error,
            "event_errors": self.events.errors,
        }
        return result
