"""The dashboard must reject old/unverified AI names independently of upstream counts."""
import copy
import json
import time

import pytest

from backend.services import ai_service


def result():
    return {"room_id": "room1", "camera": {"online": True},
            "ai": {"yolo": "running", "face_recognition": "running"},
            "liveness": {"enabled": True, "status": "running", "model": ai_service.LIVENESS_MODEL},
            "metadata_age_seconds": 0.1, "people_count": 1, "recognized_count": 99,
            "performance": {"processed_frames": 10},
            "people": [{"observed": True, "track_id": 1, "bbox": {}, "face": {
                "status": "known", "identity_state": "confirmed", "detected": True,
                "name": "Synthetic", "similarity": 0.9, "matched_at": time.time(),
                "liveness": {"status": "live", "score": 0.99, "threshold": 0.8,
                             "model": ai_service.LIVENESS_MODEL}}}]}


@pytest.fixture
def sink(monkeypatch):
    recorded = []
    monkeypatch.setattr(ai_service, "states", {"room1": {}})
    monkeypatch.setattr(ai_service, "_frames", {})
    monkeypatch.setattr(ai_service, "_faces", {})
    monkeypatch.setattr(ai_service, "record_faces", lambda room, faces: recorded.extend(faces))
    monkeypatch.setattr(ai_service, "status", ai_service.status)
    return recorded


def test_validated_live_face_is_counted_and_persisted_once(sink):
    payload = result()
    ai_service.apply(payload)
    ai_service.apply(payload)
    assert ai_service.states["room1"]["recognized"] == 1  # upstream count is not trusted
    assert len(sink) == 1
    assert ai_service.overlay(payload)["people"][0]["face"]["name"] == "Synthetic"


@pytest.mark.parametrize("change", [
    {"liveness": None}, {"liveness": {"status": "spoof"}},
    {"identity_state": "held"}, {"identity_state": "tracking"},
    {"matched_at": 1}, {"matched_at": time.time() + 1000},
    {"detected": False},
])
def test_unverified_faces_never_count_persist_or_show_a_name(sink, change):
    payload = result()
    payload["people"][0]["face"].update(copy.deepcopy(change))
    ai_service.apply(payload)
    assert ai_service.states["room1"]["recognized"] == 0
    assert sink == []
    assert ai_service.overlay(payload)["people"][0]["face"]["name"] is None


@pytest.mark.parametrize("field,value", [
    ("score", float("nan")), ("score", float("inf")), ("score", True),
    ("score", 1.1), ("score", 0.7), ("score", 10**400),
    ("threshold", 0), ("threshold", 0.1),
    ("threshold", float("nan")), ("model", "old-model"),
])
def test_invalid_pad_evidence_is_rejected(sink, field, value):
    payload = result()
    payload["people"][0]["face"]["liveness"][field] = value
    ai_service.apply(payload)
    assert ai_service.states["room1"]["recognized"] == 0
    assert sink == []
    json.dumps(ai_service.overlay(payload), allow_nan=False)


@pytest.mark.parametrize("state", [None, "error", "disabled"])
def test_old_or_failed_ai_cannot_claim_liveness(sink, state):
    payload = result()
    if state is None:
        payload.pop("liveness")
    else:
        payload["liveness"]["status"] = state
    ai_service.apply(payload)
    assert ai_service.states["room1"]["recognized"] == 0 and sink == []
    assert ai_service.overlay(payload)["people"][0]["face"]["name"] is None


def test_disconnect_clears_liveness_status_and_counts(sink):
    ai_service.apply(result())
    ai_service.apply(None)
    room = ai_service.states["room1"]
    assert room["recognized"] == 0 and room["liveness"]["status"] == "offline"


@pytest.mark.parametrize("age", [None, float("nan"), -1, 10**400])
def test_invalid_metadata_age_is_offline_and_cannot_break_polling(sink, age):
    payload = result()
    payload["metadata_age_seconds"] = age
    ai_service.apply(payload)
    assert ai_service.status == "offline" and sink == []
    assert ai_service.states["room1"]["recognized"] == 0
