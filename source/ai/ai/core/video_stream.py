"""Webcam / RTSP capture with a bounded buffer and interruptible reconnect backoff."""

import logging
import sys
import threading
import time
from collections import deque
from collections.abc import Callable

import cv2

from ai.config import Settings
from ai.core.frame_buffer import FramePacket, LatestFrameBuffer

log = logging.getLogger(__name__)


class VideoStream:
    def __init__(
        self, settings: Settings, capture_factory: Callable | None = None
    ) -> None:
        self.settings = settings
        self.buffer = LatestFrameBuffer()
        self._capture_factory = capture_factory or self._open_capture
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._online = False
        self._error: str | None = None
        self._session = 0
        self._sequence = 0
        self._times: deque[float] = deque(maxlen=120)

    def _open_capture(self):
        cfg = self.settings
        if cfg.camera_mode == "rtsp":
            # Timeout properties must be supplied at open, not cap.set() afterwards.
            return cv2.VideoCapture(
                cfg.rtsp_url, cv2.CAP_FFMPEG,
                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, cfg.camera_open_timeout_ms,
                 cv2.CAP_PROP_READ_TIMEOUT_MSEC, cfg.camera_read_timeout_ms],
            )
        backends = {
            "dshow": [cv2.CAP_DSHOW], "msmf": [cv2.CAP_MSMF], "any": [cv2.CAP_ANY],
            "auto": [cv2.CAP_DSHOW, cv2.CAP_MSMF] if sys.platform == "win32"
            else [cv2.CAP_ANY],
        }
        for backend in backends[cfg.webcam_backend]:
            capture = cv2.VideoCapture(cfg.webcam_id, backend)
            if capture.isOpened():
                capture.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.camera_width)
                capture.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.camera_height)
                capture.set(cv2.CAP_PROP_FPS, cfg.camera_fps)
                capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # best effort, backend-dependent
                return capture
            capture.release()
        raise OSError("Cannot open webcam; check WEBCAM_ID, permissions and other camera apps")

    def start(self) -> "VideoStream":
        if self._thread and self._thread.is_alive():
            return self
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name=f"capture-{self.settings.room_id}", daemon=True
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            timeout = (self.settings.camera_open_timeout_ms
                       + self.settings.camera_read_timeout_ms) / 1000 + 1
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                # Some webcam drivers ignore read timeouts; never concurrently release a cap
                # while another thread reads it (native-code crash on some OpenCV backends).
                log.warning("Camera driver is still blocked; daemon capture will exit with process")
        self._set_offline(None)

    def status(self) -> dict:
        with self._lock:
            now = time.monotonic()
            fresh = bool(self._times and now - self._times[-1]
                         < self.settings.camera_stale_seconds)
            online = self._online and fresh
            fps = 0.0
            if online and len(self._times) > 1:
                span = self._times[-1] - self._times[0]
                fps = (len(self._times) - 1) / span if span > 0 else 0.0
            return {
                "online": online, "fps": round(fps, 2), "session": self._session,
                "frames_captured": self._sequence, "error": self._error,
            }

    def _set_offline(self, error: str | None) -> None:
        self.buffer.clear()
        with self._lock:
            was_online = self._online
            self._online = False
            self._error = error
            self._times.clear()
        if was_online:
            if error:
                log.warning("Camera disconnected (%s)", self.settings.room_id)
            else:
                log.info("Camera stopped (%s)", self.settings.room_id)

    def _run(self) -> None:
        attempts = 0
        while not self._stop.is_set():
            capture = None
            try:
                # Do not log URLs: RTSP sources may contain credentials.
                log.info("Opening %s camera (%s)", self.settings.camera_mode,
                         self.settings.room_id)
                capture = self._capture_factory()
                if not capture.isOpened():
                    raise OSError("Camera open failed")
                first_frame = True
                while not self._stop.is_set():
                    ok, frame = capture.read()
                    if self._stop.is_set():
                        break
                    if not ok or frame is None or frame.size == 0:
                        raise OSError("Camera read failed")
                    now = time.monotonic()
                    with self._lock:
                        if first_frame:
                            self._session += 1
                        self._sequence += 1
                        self._times.append(now)
                        self._online = True
                        self._error = None
                        sequence, session = self._sequence, self._session
                    self.buffer.publish(FramePacket(sequence, session, now, time.time(), frame))
                    if first_frame:
                        log.info("Camera connected (%s), session %s",
                                 self.settings.room_id, session)
                        first_frame = False
                    attempts = 0
            except Exception as exc:
                # Third-party exceptions can embed the source URL. Log the type only.
                self._set_offline(type(exc).__name__)
                log.warning("Camera unavailable (%s); check source and permissions",
                            type(exc).__name__)
            finally:
                if capture is not None:
                    capture.release()
            if not self._stop.is_set():
                delays = self.settings.reconnect_delays
                delay = delays[min(attempts, len(delays) - 1)]
                attempts += 1
                log.info("Camera reconnecting in %.1fs", delay)
                self._stop.wait(delay)
