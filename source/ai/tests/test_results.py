import time

import numpy as np

from ai.config import Settings
from ai.core.ai_pipeline import AIPipeline
from ai.core.frame_buffer import FramePacket, LatestFrameBuffer
from ai.core.result_manager import ResultManager
from ai.detection.person_tracker import TrackObservation


def test_latest_frame_overwrites_and_clear_drops_stale_frame():
    buffer = LatestFrameBuffer()
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    for sequence in range(100):
        buffer.publish(FramePacket(sequence, 1, 10, 1000, frame))
    assert buffer.latest().sequence == 99
    assert buffer.latest(99) is None
    buffer.clear()
    assert buffer.latest() is None


def test_result_coordinates_are_clamped_and_unprocessed_faces_are_not_unknown():
    pipeline = AIPipeline(Settings(_env_file=None), "camera")
    pipeline.frame_shape = (100, 200)
    pipeline.sequence = 3
    pipeline.counter.update([TrackObservation(12, (-10, 20, 240, 80), 0.9)],
                            time.monotonic(), 3)
    result = pipeline.result({"online": True, "fps": 15})
    assert result["people_count"] == 1
    assert result["unknown_count"] == 0
    assert result["unrecognized_count"] == 1
    assert result["people"][0]["bbox"] == {"x": 0, "y": 0.2, "w": 1, "h": 0.6}
    assert result["people"][0]["face"]["status"] == "not_processed"
    manager = ResultManager()
    manager.publish(result)
    manager.latest()["people"].clear()
    assert len(manager.latest()["people"]) == 1
