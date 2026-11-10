import cv2
import numpy as np
import pytest

from ai.config import Settings
from ai.database.database import Database
from ai.recognition.face_database import FaceDatabase, SQLiteEmbeddingStore
from ai.recognition.face_detector import DetectedFace, normalize
from ai.recognition.face_registration import FaceRegistration, RegistrationError
from tests.pad_fixture import live_pad


def image_bytes(value):
    ok, encoded = cv2.imencode(".png", np.full((80, 80, 3), value, dtype=np.uint8))
    assert ok
    return encoded.tobytes()


class FakeFaceDetector:
    device = "cpu"

    def detect(self, image):
        vector = np.zeros(512, dtype=np.float32)
        vector[0] = 1
        face = DetectedFace((10, 10, 50, 50), vector, 0.99, live_pad())
        level = image.mean()
        return [] if level < 50 else [face] if level < 150 else [face, face]


def library(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path)
    db = Database(tmp_path / "test.sqlite3")
    gallery = FaceDatabase(SQLiteEmbeddingStore(db), cfg.face_model)
    return db, gallery, FaceRegistration(cfg, db, FakeFaceDetector(), gallery)


def test_registration_rejects_invalid_photos_and_atomically_replaces_library(tmp_path):
    db, gallery, registration = library(tmp_path)
    photos = [(f"{index}.png", image_bytes(100)) for index in range(3)]
    registered = registration.register("Demo", "SV001", photos + [
        ("empty.jpg", b""), ("none.png", image_bytes(0)), ("group.png", image_bytes(200)),
    ])
    assert registered["valid_faces"] == 3
    assert {p["reason"] for p in registered["rejected"]} == {
        "invalid_image", "no_face", "multiple_faces",
    }
    vector = np.zeros(512, np.float32)
    vector[0] = 1
    assert gallery.match(vector, 0.45)["person_id"] == registered["person_id"]
    again = registration.register("Renamed", "SV001", photos)
    assert again["person_id"] == registered["person_id"]
    assert len(list(tmp_path.rglob("*.jpg"))) == 3
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM face_embeddings").fetchone()[0] == 4
    assert registration.delete(registered["person_id"])
    assert db.person(registered["person_id"]) is not None
    assert not list(tmp_path.rglob("*.jpg"))
    assert gallery.match(vector, 0.45)["status"] == "unknown"


def test_all_invalid_registration_leaves_no_person_or_files(tmp_path):
    db, _, registration = library(tmp_path)
    with pytest.raises(RegistrationError) as error:
        registration.register("Demo", "SV001", [(str(i), image_bytes(0)) for i in range(3)])
    assert len(error.value.rejected) == 3
    assert db.persons() == []
    assert not list(tmp_path.rglob("*.jpg"))


def test_person_deletion_removes_orphans_even_if_gallery_reload_fails(tmp_path, monkeypatch):
    db, gallery, registration = library(tmp_path)
    registered = registration.register("Demo", "SV001", [
        (f"{i}.png", image_bytes(100)) for i in range(3)
    ])
    orphan = tmp_path / "faces/SV001/interrupted-generation/old.jpg"
    orphan.parent.mkdir()
    orphan.write_bytes(b"interrupted upload")

    def fail(model):
        raise OSError("database reload failed")

    monkeypatch.setattr(gallery.store, "embedding_rows", fail)
    with pytest.raises(OSError):
        registration.delete(registered["person_id"], delete_person=True)
    assert db.person(registered["person_id"]) is None
    assert not (tmp_path / "faces/SV001").exists()


@pytest.mark.parametrize("vector", [np.zeros(512), np.ones(8), np.full(512, np.nan)])
def test_invalid_embeddings_are_rejected(vector):
    with pytest.raises(ValueError):
        normalize(vector)
