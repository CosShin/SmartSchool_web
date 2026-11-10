"""Opt-in face crops only; never persist camera frames by default."""

import logging
import re
from datetime import UTC, datetime
from uuid import uuid4

import cv2

from ai.config import Settings

log = logging.getLogger(__name__)


class SnapshotManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.data_dir.resolve()

    def save(self, frame, face: dict, room_id: str) -> str | None:
        enabled = (self.settings.save_face_snapshots if face["status"] == "known"
                   else self.settings.save_unknown_snapshots)
        if not enabled or frame is None or not face.get("bbox"):
            return None
        box = face["bbox"]
        height, width = frame.shape[:2]
        x1, y1 = max(0, int(box["x"] * width)), max(0, int(box["y"] * height))
        x2 = min(width, int((box["x"] + box["w"]) * width))
        y2 = min(height, int((box["y"] + box["h"]) * height))
        if x2 <= x1 or y2 <= y1:
            return None
        room = re.sub(r"[^A-Za-z0-9_-]", "_", room_id)[:80] or "room"
        relative = (f"snapshots/{room}/{datetime.now(UTC):%Y-%m-%d}/{uuid4().hex}.jpg")
        path = self.root / relative
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(path), frame[y1:y2, x1:x2]):
                raise OSError("Snapshot encode failed")
            return relative
        except Exception:
            log.exception("Snapshot could not be saved")
            return None

    def delete(self, relative: str) -> None:
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root / "snapshots"):
            raise ValueError("Invalid snapshot path")
        path.unlink(missing_ok=True)
