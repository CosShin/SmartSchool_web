import json
import time
from types import SimpleNamespace

import numpy as np
import pytest

from ai.config import Settings
from ai.core.ai_pipeline import AIPipeline
from ai.core.frame_buffer import FramePacket
from ai.core.service import ServiceRuntime
from ai.detection.types import TrackObservation
from ai.recognition.face_database import FaceDatabase
from ai.recognition.face_detector import DetectedFace
from ai.recognition.face_recognizer import FaceRecognizer
from ai.recognition.face_stabilizer import FaceStabilizer
from ai.recognition.types import FaceObservation
from tests.pad_fixture import live_pad


def vector(cosine=1.0):
    result = np.zeros(512, np.float32)
    result[:2] = cosine, np.sqrt(max(0, 1 - cosine**2))
    return result


def evidence(now, score=0.8, cosine=1, person=1, candidate=None, margin=1.0, x=0.2):
    known = score >= 0.45
    payload = {
        "detected": True, "status": "known" if known else "unknown",
        "name": f"Demo {person}" if known else "Unknown", "person_id": person if known else None,
        "student_code": f"TEST{person}" if known else None, "similarity": score,
        "bbox": {"x": x, "y": 0.1, "w": 0.1, "h": 0.2},
        "matched_at": 1_000_000 + now, "frame_sequence": int(now * 100),
        "liveness": live_pad(),
    }
    return FaceObservation(payload, vector(cosine), candidate or person, margin)


def confirmed():
    tracker = FaceStabilizer(Settings(_env_file=None))
    tracker.observe(12, evidence(10), 10)
    tracker.observe(12, evidence(10.35), 10.35)
    assert tracker.face(12, 10.35)["status"] == "known"
    return tracker


def test_initial_identity_requires_consecutive_unambiguous_matches():
    tracker = FaceStabilizer(Settings(_env_file=None))
    tracker.observe(12, evidence(10), 10)
    assert tracker.face(12, 10)["identity_state"] == "confirming"
    assert tracker.face(12, 10)["person_id"] is None
    tracker.observe(12, None, 10.2)
    tracker.observe(12, evidence(10.4), 10.4)
    assert tracker.face(12, 10.4)["status"] == "unknown"
    tracker.observe(12, evidence(10.75), 10.75)
    assert tracker.face(12, 10.75)["name"] == "Demo 1"


def test_mild_head_turn_uses_verified_live_anchor_without_lowering_initial_gate():
    tracker = confirmed()
    for now in np.arange(10.7, 20, 0.35):
        tracker.observe(12, evidence(now, score=0.35, cosine=0.75), now)
        result = tracker.face(12, now)
        assert result["name"] == "Demo 1"
        assert result["match_status"] == "unknown"
        assert result["identity_state"] == "tracking"
        assert result["identity_similarity"] == pytest.approx(0.75)
    # A previously unseen body track cannot start Known from the same weak gallery score.
    tracker.observe(15, evidence(20, score=0.35, cosine=0.75), 20)
    assert tracker.face(15, 20)["status"] == "unknown"


def test_low_confidence_frames_do_not_refresh_the_hold_deadline():
    tracker = confirmed()
    for now in (10.7, 11.05, 11.4, 11.75, 12.1):
        tracker.observe(12, evidence(now, score=0.29, cosine=0.4), now)
        result = tracker.face(12, now)
        assert result["status"] == "known" and result["identity_state"] == "held"
        assert result["identity_expires_at"] == pytest.approx(1_000_012.35)
    tracker.observe(12, evidence(12.4, score=0.29, cosine=0.4), 12.4)
    assert tracker.face(12, 12.4)["status"] == "unknown"


def test_missing_face_is_held_briefly_without_a_stale_face_box():
    tracker = confirmed()
    tracker.observe(12, None, 10.7)
    held = tracker.face(12, 11)
    assert held["status"] == "known" and held["detected"] is False
    assert "bbox" not in held
    assert tracker.face(12, 12.4)["person_id"] is None


def test_different_unregistered_face_clears_the_old_name_immediately():
    tracker = confirmed()
    tracker.observe(12, evidence(10.7, score=0.15, cosine=0), 10.7)
    assert tracker.face(12, 10.7)["name"] == "Unknown"


def test_different_registered_identity_never_inherits_the_old_name():
    tracker = confirmed()
    tracker.observe(12, evidence(10.7, person=2, cosine=0.8), 10.7)
    assert tracker.face(12, 10.7)["person_id"] is None
    tracker.observe(12, evidence(11.05, person=2, cosine=0.8), 11.05)
    assert tracker.face(12, 11.05)["person_id"] == 2


def test_weak_matches_do_not_update_anchor_and_cause_identity_drift():
    tracker = confirmed()
    tracker.observe(12, evidence(10.7, score=0.35, cosine=0.65), 10.7)
    assert tracker.face(12, 10.7)["identity_state"] == "tracking"
    # Similar to the previous weak frame, but incompatible with the verified anchor.
    tracker.observe(12, evidence(11.05, score=0.35, cosine=0.2), 11.05)
    assert tracker.face(12, 11.05)["status"] == "unknown"


def test_ambiguous_identities_and_abrupt_face_jump_are_not_held_as_known():
    tracker = FaceStabilizer(Settings(_env_file=None))
    for now in (10, 10.35, 10.7):
        tracker.observe(12, evidence(now, margin=0.02), now)
        assert tracker.face(12, now)["status"] == "unknown"
    tracker = confirmed()
    tracker.observe(12, evidence(10.7, score=0.35, x=0.8), 10.7)
    assert tracker.face(12, 10.7)["status"] == "unknown"


def test_removed_tracks_and_reset_discard_all_identity_state():
    tracker = confirmed()
    tracker.retain({15})
    assert tracker.face(12, 10.8) is None
    tracker.observe(15, evidence(10.8), 10.8)
    tracker.reset()
    assert tracker.face(15, 10.8) is None


def test_gallery_margin_compares_people_not_multiple_samples_of_one_person():
    rows = [{"person_id": person, "student_code": f"TEST{person}", "name": f"Demo {person}",
             "embedding": embedding.astype("<f4").tobytes()}
            for person, embedding in ((1, vector()), (1, vector(0.99)), (2, vector(0.2)))]
    gallery = FaceDatabase(SimpleNamespace(embedding_rows=lambda model: rows), "buffalo_l")
    gallery.refresh()
    result, candidate, margin = gallery.match_with_evidence(vector(), 0.45)
    assert result["person_id"] == candidate == 1 and margin == pytest.approx(0.8)


def test_pipeline_resets_identity_on_gallery_change_and_camera_reconnection():
    from ultralytics.engine.results import Boxes

    rows = [{"person_id": 1, "student_code": "TEST1", "name": "Demo 1",
             "embedding": vector().astype("<f4").tobytes()}]
    gallery = FaceDatabase(SimpleNamespace(embedding_rows=lambda model: rows.copy()), "buffalo_l")
    gallery.refresh()
    detector = SimpleNamespace(device="cpu", detect=lambda image: [
        DetectedFace((20, 10, 50, 40), vector(), 0.99, live_pad())
    ])
    pipeline = AIPipeline(Settings(_env_file=None))
    pipeline.face_recognizer = FaceRecognizer(detector, gallery, 0.45)
    pipeline.detector = SimpleNamespace(device="cpu", detect=lambda frame: Boxes(
        np.array([[0, 0, 90, 100, 0.9, 0]], np.float32), (100, 100)))
    pipeline.tracker = SimpleNamespace(reset=lambda: None, retained_track_ids={12},
                                      update=lambda boxes, now: [
                                          TrackObservation(12, (0, 0, 90, 100), 0.9)])
    frame = np.zeros((100, 100, 3), np.uint8)

    def process(sequence, session=1):
        pipeline._face_due = 0
        pipeline.process(FramePacket(sequence, session, time.monotonic(), time.time(), frame))
        return pipeline.result({"online": True, "fps": 30})

    process(1)
    result = process(2)
    assert result["recognized_count"] == 1
    json.dumps(result, allow_nan=False)  # No live embedding vectors escape into metadata.
    assert process(3, session=2)["recognized_count"] == 0
    assert process(4, session=2)["recognized_count"] == 1
    rows.clear()
    gallery.refresh()
    assert pipeline.result({"online": True, "fps": 30})["recognized_count"] == 0


@pytest.mark.parametrize("age,expected", [(0.5, 0), (3.0, 0)])
def test_api_does_not_count_held_identity_without_fresh_pad(monkeypatch, age, expected):
    from ai.core import service as service_module

    cfg = Settings(_env_file=None, track_timeout_seconds=10)
    runtime = ServiceRuntime(cfg, load_models=False)
    runtime.gallery = SimpleNamespace(generation=1)
    runtime.events = SimpleNamespace(errors=0)
    now = time.time()
    face = {"detected": False, "status": "known", "name": "Demo", "person_id": 1,
            "similarity": None, "matched_at": None, "identity_expires_at": now + 2}
    runtime.worker.results.publish({
        "face_library_generation": 1, "timestamp": now, "frame_timestamp": now,
        "people_count": 1, "people": [{"seconds_since_seen": 0, "face": face}],
    })
    monkeypatch.setattr(service_module, "time", SimpleNamespace(time=lambda: now + age))
    assert runtime.results()["recognized_count"] == expected
