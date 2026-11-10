from dataclasses import replace

import numpy as np
import pytest

from ai.recognition.face_registration import CapturedFace, DuplicateEnrollment, RegistrationError
from tests.pad_fixture import live_pad
from tests.test_face_library import image_bytes, library


def samples():
    vector = np.zeros(512, np.float32)
    vector[0] = 1
    return [CapturedFace(vector, image_bytes(100+i), live_pad(), i, 1) for i in range(3)]


def test_server_verified_samples_keep_original_embedding_and_do_not_reprocess_jpeg(tmp_path):
    db, gallery, registration = library(tmp_path)
    registration.detector = None  # capture already passed PAD on the original source frame
    result = registration.register_captured("Synthetic", "CAM001", samples())
    assert result["valid_faces"] == 3 and db.persons()[0]["photo_count"] == 3
    assert gallery.match(samples()[0].embedding, 0.45)["name"] == "Synthetic"


@pytest.mark.parametrize("change", [{"liveness": None}, {"liveness": {"status": "spoof"}},
                                    {"sequence": 0}, {"session": 2}])
def test_unverified_repeated_or_mixed_session_samples_cannot_be_saved(tmp_path, change):
    db, _, registration = library(tmp_path)
    captured = samples()
    captured[1] = replace(captured[1], **change)
    with pytest.raises(RegistrationError):
        registration.register_captured("Synthetic", "BAD1", captured)
    assert db.persons() == [] and not list(tmp_path.rglob("*.jpg"))


def test_duplicate_check_is_inside_atomic_commit_even_if_another_request_created_person(tmp_path):
    db, _, registration = library(tmp_path)
    person = db.create_person("Existing", "CAM001")
    with pytest.raises(DuplicateEnrollment):
        registration.register_captured("Wrong name", "CAM001", samples())
    assert db.person(person["id"])["name"] == "Existing"
    assert db.persons()[0]["photo_count"] == 0
    assert not list(tmp_path.rglob("*.jpg"))
