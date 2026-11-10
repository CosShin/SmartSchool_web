import time
from types import SimpleNamespace

import numpy as np

from ai.config import Settings
from ai.core.ai_pipeline import AIPipeline
from ai.core.frame_buffer import FramePacket
from ai.detection.types import TrackObservation
from ai.recognition.face_detector import DetectedFace
from ai.recognition.face_recognizer import FaceRecognizer
from tests.pad_fixture import live_pad


def test_a_face_is_associated_to_only_one_body_and_unassociated_faces_are_reported():
    embedding = np.zeros(512, np.float32)
    embedding[0] = 1
    faces = [DetectedFace((30, 10, 50, 30), embedding, 0.9, live_pad()),
             DetectedFace((160, 10, 180, 30), embedding, 0.9, live_pad())]
    detector = SimpleNamespace(detect=lambda frame: faces)
    gallery = SimpleNamespace(match_with_evidence=lambda vector, threshold: ({
        "detected": True, "status": "known", "name": "Demo", "person_id": 1,
        "student_code": "SV001", "similarity": 0.9,
    }, 1, 1.0))
    recognizer = FaceRecognizer(detector, gallery, 0.45)
    bodies = [TrackObservation(12, (10, 0, 100, 100), 0.9),
              TrackObservation(15, (0, 0, 110, 100), 0.8)]
    matches, unassociated = recognizer.recognize(np.zeros((100, 200, 3), np.uint8), bodies)
    assert len(matches) == 1 and unassociated == 1
    for value in matches.values():
        assert all(0 <= coordinate <= 1 for coordinate in value.payload["bbox"].values())


def test_face_module_failure_does_not_stop_tracking_or_counting():
    from ultralytics.engine.results import Boxes

    now = time.monotonic()
    pipeline = AIPipeline(Settings(_env_file=None))
    pipeline.detector = SimpleNamespace(
        device="cpu", detect=lambda frame: Boxes(np.array([[10, 0, 80, 100, 0.9, 0]],
                                                         np.float32), (100, 100)),
    )
    pipeline.tracker = SimpleNamespace(reset=lambda: None, retained_track_ids={12},
                                       update=lambda boxes, now: [
                                           TrackObservation(12, (10, 0, 80, 100), 0.9)])

    def fail(*args):
        raise RuntimeError("face module unavailable")

    pipeline.face_recognizer = SimpleNamespace(
        recognize=fail, detector=SimpleNamespace(device="cpu"),
        gallery=SimpleNamespace(generation=1),
    )
    pipeline.process(FramePacket(1, 1, now, 1000, np.zeros((100, 100, 3), np.uint8)))
    result = pipeline.result({"online": True, "fps": 30})
    assert result["people_count"] == 1
    assert result["ai"] == {"yolo": "running", "face_recognition": "error"}
    assert result["performance"]["face_errors"] == 1
