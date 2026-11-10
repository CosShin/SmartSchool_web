import threading
import time

import numpy as np

from ai.config import Settings
from ai.core.video_stream import VideoStream


def wait_until(predicate, timeout=2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("Capture condition did not become true")


class FakeCapture:
    def __init__(self, disconnect=None, permit=None):
        self.disconnect = disconnect
        self.permit = permit
        self.reads = 0
        self.released = False

    def isOpened(self):
        return True

    def read(self):
        if self.permit:
            self.permit.wait(timeout=1)
        if self.disconnect and self.reads:
            self.disconnect.wait(timeout=1)
            return False, None
        time.sleep(0.005)
        self.reads += 1
        return True, np.zeros((48, 64, 3), dtype=np.uint8)

    def release(self):
        self.released = True


def test_disconnect_clears_stale_frame_and_reconnect_starts_new_session():
    disconnect, permit, reconnect = threading.Event(), threading.Event(), threading.Event()
    first, second = FakeCapture(disconnect=disconnect), FakeCapture(permit=permit)
    captures = iter([first, second])

    def factory():
        capture = next(captures)
        if capture is second:
            reconnect.set()
        return capture

    stream = VideoStream(Settings(_env_file=None, reconnect_delays=(0.02,)), factory)
    try:
        stream.start()
        wait_until(lambda: stream.status()["online"])
        assert stream.buffer.latest().session == 1
        disconnect.set()
        assert reconnect.wait(1)
        assert stream.status()["online"] is False
        assert stream.buffer.latest() is None
        permit.set()
        wait_until(lambda: stream.status()["session"] == 2)
        assert stream.buffer.latest().session == 2
    finally:
        disconnect.set()
        permit.set()
        stream.stop()
    assert first.released and second.released


def test_open_failure_retries_without_crashing_and_stop_interrupts_backoff():
    calls = []

    def fail():
        calls.append(time.monotonic())
        raise OSError("rtsp://username:secret@host/live")

    stream = VideoStream(Settings(_env_file=None, reconnect_delays=(0.02, 0.04)), fail)
    stream.start()
    try:
        wait_until(lambda: len(calls) >= 3)
        assert stream.status()["online"] is False
        assert stream.status()["error"] == "OSError"
        assert stream.buffer.latest() is None
    finally:
        stream.stop()
    assert not stream._thread.is_alive()
