import threading
import time
from types import SimpleNamespace

import numpy as np

from ai.config import Settings
from ai.core.ai_pipeline import AIPipeline
from ai.core.frame_buffer import FramePacket
from ai.detection.types import TrackObservation


def test_inference_error_expires_people_and_publishes_degraded_result():
    class BrokenDetector:
        device = "cpu"

        def detect(self, frame):
            raise RuntimeError("simulated model failure")

    pipeline = AIPipeline(Settings(_env_file=None, track_timeout_seconds=0.05))
    pipeline.detector = BrokenDetector()
    now = time.monotonic()
    pipeline.session = 1
    pipeline.counter.update([TrackObservation(12, (1, 1, 10, 10), 0.9)], now - 0.1, 1)
    packet = FramePacket(2, 1, now, time.time(), np.zeros((20, 20, 3), dtype=np.uint8))
    pipeline.process(packet)
    result = pipeline.result({"online": True, "fps": 30})
    assert result["camera"]["online"] is True
    assert result["ai"]["yolo"] == "error"
    assert result["people_count"] == 0
    assert result["performance"]["errors"] == 1


def test_cuda_initialization_failure_retries_on_cpu(monkeypatch):
    from ai.detection import person_detector

    moves = []

    class Model:
        def to(self, device):
            moves.append(device)
            if device == "cuda":
                raise RuntimeError("simulated CUDA driver failure")

    monkeypatch.setattr(person_detector.torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(person_detector, "YOLO", lambda *args, **kwargs: Model())
    detector = person_detector.PersonDetector(Settings(_env_file=None))
    assert detector.device == "cpu"
    assert moves == ["cuda", "cpu"]


def test_face_cuda_inference_failure_retries_on_cpu_without_loading_a_model():
    from ai.recognition.face_detector import FaceDetector

    providers = []
    calls = []

    def get(image):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("simulated CUDA failure")
        vector = np.zeros(512, np.float32)
        vector[0] = 1
        return [SimpleNamespace(bbox=(0, 0, 10, 10), embedding=vector, det_score=0.9,
                                liveness={"status": "ok", "is_live": True, "live_score": 0.99})]

    detector = FaceDetector.__new__(FaceDetector)
    detector._lock = threading.Lock()
    detector.device = "cuda"
    detector.liveness_threshold = 0.8
    detector._app = SimpleNamespace(get=get, models={
        "recognition": SimpleNamespace(session=SimpleNamespace(set_providers=providers.append)),
    }, addons={"liveness": SimpleNamespace(
        session=SimpleNamespace(set_providers=providers.append))})
    assert len(detector.detect(np.zeros((20, 20, 3), np.uint8))) == 1
    assert detector.device == "cpu" and providers == [["CPUExecutionProvider"]] * 2
