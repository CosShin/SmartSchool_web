"""A separate ByteTrack instance per camera; no tracker state shared between rooms."""

import math
from argparse import Namespace

from ultralytics.trackers.byte_tracker import BYTETracker

from ai.config import Settings
from ai.detection.types import TrackObservation


class RoomByteTracker(BYTETracker):
    @staticmethod
    def reset_id():
        # BYTETracker normally resets a process-global STrack counter on construction/reset.
        # Keep IDs monotonic so starting another room cannot reuse an existing room's IDs.
        pass


class PersonTracker:
    def __init__(self, settings: Settings) -> None:
        self.timeout = settings.track_timeout_seconds
        self._args = Namespace(
            track_high_thresh=settings.person_confidence,
            track_low_thresh=settings.track_low_confidence,
            new_track_thresh=settings.person_confidence,
            match_thresh=settings.track_match_threshold,
            track_buffer=max(1, math.ceil(self.timeout * settings.yolo_fps)),
            fuse_score=True,
        )
        # BYTETracker scales its buffer by frame_rate/30; 30 keeps our tick count exact.
        self._tracker = RoomByteTracker(self._args, frame_rate=30)
        self._last_seen: dict[int, float] = {}

    def reset(self) -> None:
        self._tracker.reset()
        self._last_seen.clear()

    @property
    def retained_track_ids(self) -> set[int]:
        """Include temporarily lost tracks, exclude those ByteTrack retired as duplicates."""
        return {
            track.track_id
            for track in self._tracker.tracked_stracks + self._tracker.lost_stracks
        }

    def _expire(self, now: float) -> None:
        expired = {key for key, last in self._last_seen.items() if now - last >= self.timeout}
        if not expired:
            return
        # Wall time also expires tracker state: slow inference must not stretch a 2-second
        # timeout into 20 seconds merely because fewer tracker ticks were processed.
        for field in ("tracked_stracks", "lost_stracks"):
            retained = []
            for track in getattr(self._tracker, field):
                if track.track_id in expired:
                    track.mark_removed()
                else:
                    retained.append(track)
            setattr(self._tracker, field, retained)
        for key in expired:
            self._last_seen.pop(key, None)

    def update(self, boxes, now: float) -> list[TrackObservation]:
        self._expire(now)
        tracks = self._tracker.update(boxes)
        observations = []
        for row in tracks:
            # Ultralytics 8.3.253: x1, y1, x2, y2, track_id, score, cls, detection_index.
            observation = TrackObservation(
                int(row[4]), tuple(float(v) for v in row[:4]), float(row[5])
            )
            self._last_seen[observation.track_id] = now
            observations.append(observation)
        return observations
