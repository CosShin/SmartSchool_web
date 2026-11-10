"""A single overwrite slot. Inference never builds a backlog of camera frames."""

import threading
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class FramePacket:
    sequence: int
    session: int
    captured_at: float  # monotonic, for timeouts and latency
    timestamp: float  # Unix time, for consumers
    frame: np.ndarray  # read-only by contract; copy before drawing


class LatestFrameBuffer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._packet: FramePacket | None = None

    def publish(self, packet: FramePacket) -> None:
        with self._lock:
            self._packet = packet

    def latest(self, after_sequence: int = -1) -> FramePacket | None:
        with self._lock:
            packet = self._packet
            return packet if packet and packet.sequence > after_sequence else None

    def clear(self) -> None:
        with self._lock:
            self._packet = None
