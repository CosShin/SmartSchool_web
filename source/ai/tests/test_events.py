import time

import numpy as np

from ai.config import Settings
from ai.database.database import Database
from ai.events.event_manager import EventManager
from tests.pad_fixture import live_pad


def scene(person_id=None, track_id=12, detected=True, count=1):
    return {
        "camera": {"online": True, "session": 1}, "people_count": count,
        "frame_sequence": 1,
        "people": [{"track_id": track_id, "observed": True, "face": {
            "detected": detected, "person_id": person_id,
            "name": "Demo" if person_id else "Unknown", "similarity": 0.8,
            "status": "known" if person_id else "unknown",
            "identity_state": "confirmed" if person_id else "unknown",
            "matched_at": time.time(), "liveness": live_pad(),
        }}] if count else [],
    }


def test_known_cooldown_is_per_identity_and_survives_hidden_face(tmp_path):
    db = Database(tmp_path / "events.sqlite3")
    person = db.create_person("Demo", "SV001")
    events = EventManager(Settings(_env_file=None, data_dir=tmp_path), db)
    for index in range(100):
        events.process(scene(person["id"]), now=index / 10)
    assert len(events.history()["face_events"]) == 1
    events.process(scene(person["id"], detected=False), now=9.95)
    events.process(scene(person["id"]), now=10)
    assert len(events.history()["face_events"]) == 2
    # A duplicate body track for the same identity must share the cooldown.
    events.process(scene(person["id"], track_id=15), now=10.1)
    assert len(events.history()["face_events"]) == 2
    events.process(scene(count=0), now=11)
    events.process(scene(person["id"], track_id=18), now=11.1)
    assert len(events.history()["face_events"]) == 3


def test_unknown_cooldown_and_history_deletion(tmp_path):
    db = Database(tmp_path / "events.sqlite3")
    events = EventManager(Settings(_env_file=None, data_dir=tmp_path), db)
    for index in range(300):
        events.process(scene(), now=index / 10)
    assert len(events.history()["face_events"]) == 1
    events.process(scene(), now=30)
    assert len(events.history()["face_events"]) == 2
    assert not list(tmp_path.rglob("*.jpg"))
    assert events.delete_history(room_id="other-room") == 0
    assert events.delete_history() > 0
    assert events.history() == {"events": [], "face_events": []}


def test_classification_flapping_does_not_reset_cooldown(tmp_path):
    db = Database(tmp_path / "events.sqlite3")
    person = db.create_person("Demo", "SV001")
    events = EventManager(Settings(_env_file=None, data_dir=tmp_path), db)
    for index in range(100):
        events.process(scene(person["id"] if index % 2 else None), now=index / 100)
    assert len(events.history()["face_events"]) == 2  # one Known and one Unknown


def test_opt_in_snapshot_follows_cooldown_and_is_deleted_with_history(tmp_path):
    db = Database(tmp_path / "events.sqlite3")
    cfg = Settings(_env_file=None, data_dir=tmp_path, save_unknown_snapshots=True)
    events = EventManager(cfg, db)
    result = scene()
    result["people"][0]["face"].update(
        bbox={"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5}, frame_sequence=1
    )
    frame = np.zeros((80, 80, 3), np.uint8)
    for index in range(100):
        events.process(result, frame, now=index / 10)
    assert len(list(tmp_path.rglob("*.jpg"))) == 1
    events.delete_history()
    assert not list(tmp_path.rglob("*.jpg"))


def test_event_database_failure_does_not_escape_or_retry_every_frame(tmp_path):
    class BrokenDatabase:
        calls = 0

        def connect(self):
            self.calls += 1
            raise OSError("database offline")

    db = BrokenDatabase()
    events = EventManager(Settings(_env_file=None, data_dir=tmp_path), db)
    events.process(scene(), now=0)
    first_calls = db.calls
    for index in range(1, 100):
        events.process(scene(), now=index / 10)
    assert db.calls == first_calls
    assert events.errors == first_calls


def test_temporary_or_pending_labels_do_not_generate_fresh_recognition_events(tmp_path):
    db = Database(tmp_path / "events.sqlite3")
    person = db.create_person("Demo", "TEST001")
    manager = EventManager(Settings(_env_file=None, data_dir=tmp_path), db)
    result = scene(person["id"])
    face = result["people"][0]["face"]
    for index, state in enumerate(("held", "confirming")):
        face["identity_state"] = state
        manager.process(result, now=index)
    assert manager.history()["face_events"] == []
    face.update(identity_state="tracking", similarity=0.35, identity_similarity=0.75)
    manager.process(result, now=2)
    assert manager.history()["face_events"] == []
    face.update(identity_state="confirmed", similarity=0.8, identity_similarity=0.8)
    manager.process(result, now=3)
    history = manager.history()
    assert history["face_events"][0]["confidence"] == 0.8
    recognition = next(e for e in history["events"] if e["event_type"] == "FACE_RECOGNIZED")
    assert recognition["metadata"]["gallery_similarity"] == 0.8
