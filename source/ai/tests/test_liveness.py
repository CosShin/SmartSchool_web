"""Security regressions use synthetic outputs, never students or a live camera."""

import json
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from ai.config import Settings
from ai.core.service import ServiceRuntime
from ai.detection.types import TrackObservation
from ai.recognition.face_detector import FaceDetector
from ai.recognition.face_recognizer import FaceRecognizer
from ai.recognition.face_registration import RegistrationError
from ai.recognition.liveness import decision, passed
from tests.pad_fixture import live_pad
from tests.test_face_library import image_bytes, library
from tests.test_face_stability import confirmed, evidence


@pytest.mark.parametrize("output", [
    None, {}, {"status": "input_rejected"},
    {"status": "ok", "is_live": True, "live_score": 0.1},
    {"status": "ok", "is_live": True, "live_score": float("nan")},
    {"status": "ok", "is_live": True, "live_score": float("inf")},
    {"status": "ok", "is_live": True, "live_score": 1.1},
    {"status": "ok", "is_live": True, "live_score": True},
    {"status": "ok", "is_live": 1, "live_score": 0.99},
    {"status": "ok", "is_live": False, "live_score": 0.99},
])
def test_missing_and_malformed_sdk_results_never_pass(output):
    result = decision(output, 0.8)
    assert not passed(result)
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("score,expected", [(0.2, "spoof"), (0.799, "spoof"),
                                           (0.8, "live"), (0.99, "live")])
def test_threshold_boundary_is_explicit(score, expected):
    result = decision({"status": "ok", "is_live": score >= 0.8, "live_score": score}, 0.8)
    assert result["status"] == expected
    assert passed(result) == (expected == "live")


@pytest.mark.parametrize("sdk_result", [None, {"status": "input_rejected"},
                                      {"status": "ok", "is_live": False, "live_score": 0.1}])
def test_blocked_faces_have_no_embedding_and_never_reach_gallery(sdk_result):
    # Even if a broken SDK supplies a vector, our boundary must discard it.
    detector = FaceDetector.__new__(FaceDetector)
    detector._lock = threading.Lock()
    detector.device = "cpu"
    detector.liveness_threshold = 0.8
    detector._app = SimpleNamespace(get=lambda image: [SimpleNamespace(
        bbox=(20, 10, 50, 40), embedding=np.ones(512), det_score=0.99, liveness=sdk_result)])
    frame = np.zeros((100, 100, 3), np.uint8)
    assert detector.detect(frame)[0].embedding is None

    def forbidden(*args):
        raise AssertionError("Blocked face reached identity matching")

    recognizer = FaceRecognizer(detector, SimpleNamespace(match_with_evidence=forbidden), 0.45)
    matches, _ = recognizer.recognize(frame, [TrackObservation(12, (0, 0, 90, 100), 0.99)])
    assert matches[12].embedding is None
    assert matches[12].payload["person_id"] is None
    assert matches[12].payload["status"] in {"spoof", "liveness_rejected"}


@pytest.mark.parametrize("pad", [None, dict(live_pad(), status="spoof", score=0.1),
                               dict(live_pad(), status="inconclusive", score=None)])
def test_failed_pad_immediately_clears_confirmed_identity_and_anchor(pad):
    stabilizer = confirmed()
    blocked = evidence(10.7)
    blocked.payload["liveness"] = pad
    stabilizer.observe(12, replace(blocked, embedding=None), 10.7)
    face = stabilizer.face(12, 10.7)
    assert face["name"] is None and face["person_id"] is None
    assert face["identity_state"] == "blocked"
    stabilizer.observe(12, evidence(10.8), 10.8)
    assert stabilizer.face(12, 10.8)["identity_state"] == "confirming"


@pytest.mark.parametrize("pad", [None, dict(live_pad(), status="spoof", score=0.1)])
def test_spoof_enrollment_does_not_write_or_replace_existing_profile(tmp_path, pad):
    db, gallery, registration = library(tmp_path)
    photos = [(f"{index}.png", image_bytes(100)) for index in range(3)]
    existing = registration.register("Authorized demo", "TEST1", photos)
    generation = gallery.generation
    detector = registration.detector
    registration.detector = SimpleNamespace(detect=lambda image: [
        replace(detector.detect(image)[0], embedding=None, liveness=pad)])
    with pytest.raises(RegistrationError) as error:
        registration.register("Photo attack", "TEST1", photos)
    assert all(row["reason"].startswith("liveness_") for row in error.value.rejected)
    assert db.person(existing["person_id"])["name"] == "Authorized demo"
    assert gallery.generation == generation
    assert len(list(tmp_path.rglob("*.jpg"))) == 3


@pytest.mark.parametrize("age,observed,pad,expected", [
    (0.1, True, live_pad(), 1), (1.1, True, live_pad(), 0),
    (-0.1, True, live_pad(), 0), (0.1, False, live_pad(), 0),
    (0.1, True, None, 0),
    (0.1, True, dict(live_pad(), status="spoof", score=0.1), 0),
])
def test_api_counts_only_fresh_observed_live_confirmed_faces(monkeypatch, age, observed, pad,
                                                          expected):
    from ai.core import service as module

    runtime = ServiceRuntime(Settings(_env_file=None), load_models=False)
    runtime.gallery = SimpleNamespace(generation=1)
    runtime.events = SimpleNamespace(errors=0)
    now = time.time()
    face = {"detected": True, "status": "known", "name": "Synthetic", "person_id": 1,
            "similarity": 0.9, "identity_state": "confirmed", "liveness": pad,
            "matched_at": now - age, "identity_expires_at": now + 2}
    runtime.worker.results.publish({
        "timestamp": now, "frame_timestamp": now, "face_library_generation": 1,
        "people_count": 1, "people": [{"observed": observed, "seconds_since_seen": 0,
                                       "face": face}],
    })
    monkeypatch.setattr(module, "time", SimpleNamespace(time=lambda: now))
    assert runtime.results()["recognized_count"] == expected


@pytest.mark.parametrize("score", [0, -0.1, 1.1, float("nan"), float("inf")])
def test_invalid_threshold_cannot_disable_protection(score):
    with pytest.raises(ValueError):
        Settings(_env_file=None, face_liveness_threshold=score)


def test_blocked_face_never_creates_recognition_or_unknown_snapshot(tmp_path):
    from ai.database.database import Database
    from ai.events.event_manager import EventManager
    from tests.test_events import scene

    manager = EventManager(Settings(_env_file=None, data_dir=tmp_path,
                                    save_unknown_snapshots=True, save_face_snapshots=True),
                           Database(tmp_path / "test.sqlite3"))
    result = scene()
    result["people"][0]["face"].update(
        status="spoof", liveness=dict(live_pad(), status="spoof", score=0.1))
    manager.process(result, np.zeros((80, 80, 3), np.uint8))
    assert manager.history()["face_events"] == []
    assert not list(tmp_path.rglob("*.jpg"))


def test_live_pad_without_embedding_is_still_blocked():
    stabilizer = confirmed()
    broken = replace(evidence(10.7), embedding=None)
    stabilizer.observe(12, broken, 10.7)
    face = stabilizer.face(12, 10.7)
    assert face["status"] == "liveness_rejected" and face["person_id"] is None
    assert not passed(face["liveness"])


@pytest.mark.parametrize("addon_present", [True, False])
def test_detector_requires_sdk_normal_mode_and_actual_loaded_addon(monkeypatch, addon_present):
    import insightface.app

    calls = []
    model = SimpleNamespace(session=SimpleNamespace(get_providers=lambda: ["CPUExecutionProvider"]))

    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(models={"recognition": model},
                               addons={"liveness": model} if addon_present else {},
                               prepare=lambda **options: None)

    monkeypatch.setattr(insightface.app, "FaceAnalysis", create)
    settings = Settings(_env_file=None, device="cpu")
    if addon_present:
        detector = FaceDetector(settings)
        assert detector.device == "cpu"
    else:
        with pytest.raises(RuntimeError, match="addon must be active"):
            FaceDetector(settings)
    assert calls[0]["addons"] == ["liveness"]
    assert calls[0]["liveness_mode"] == "normal"
    assert calls[0]["liveness_threshold"] == 0.8
