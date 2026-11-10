"""Temporal signals; retained tracks and repeated API reads never advance a timer."""

import copy
import logging
import math
import threading
import time
import uuid

from ai.safety.settings import SafetySettings, read_settings

log = logging.getLogger(__name__)


def iou(a, b):
    area = max(0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])) * max(
        0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    )
    return area / max(1e-9, a["w"] * a["h"] + b["w"] * b["h"] - area)


class SafetyMonitor:
    def __init__(self, settings):
        self.settings = settings
        self.path = settings.data_dir / "safety-settings.json"
        self.lock = threading.RLock()
        self.config_error = None
        try:
            self.config = read_settings(self.path)
        except Exception:
            # Broken persisted policy is visible and cannot silently activate default rules.
            self.config = SafetySettings(fire_enabled=False, crowd_enabled=False)
            self.config_error = "Cấu hình không hợp lệ; quản trị viên cần lưu lại."
        self.revision = uuid.uuid4().hex
        self.detector = None
        self.fire_status = "starting"
        self.fire_error = None
        self.fire_ms = 0
        self._retry = 0
        self._session = None
        self.started = False
        self.reset()

    def reset(self):
        self.recent_events = {}
        self.fire_candidates = []
        self.fire_boxes = []
        self.crowd_candidates = []
        self.groups = []
        self.fire_at = self.crowd_at = None
        self.fire_mono = self.crowd_mono = float("-inf")
        self.fire_sequence = self.crowd_sequence = -1
        self.due = 0

    def session(self, session):
        with self.lock:
            if session != self._session:
                self.reset()
                self._session = session

    def configure(self, data):
        policy = SafetySettings.model_validate(data)
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(policy.model_dump_json(indent=2), "utf-8")
            temporary.replace(self.path)
            self.config = policy
            self.config_error = None
            self.revision = uuid.uuid4().hex
            self.reset()
            return self.policy()

    def policy(self):
        with self.lock:
            return {
                "room_id": self.settings.room_id,
                "revision": self.revision,
                "settings": self.config.model_dump(),
                "config_error": self.config_error,
            }

    def load(self):
        if self.detector or time.monotonic() < self._retry:
            return
        try:
            from ai.safety.fire_detector import FireDetector

            self.detector = FireDetector(
                self.settings.data_dir / "models" / "fire-smoke.onnx", self.settings.device
            )
            self.fire_status, self.fire_error = "running", None
        except Exception as exc:
            self.fire_status = "error"
            self.fire_error = "Model lửa/khói chưa sẵn sàng: " + type(exc).__name__
            self._retry = time.monotonic() + 30
            log.exception("Fire detector unavailable; other AI branches continue")

    def start(self):
        self.started = True
        if self.config.fire_enabled:
            self.load()

    def fire(self, packet):
        self.session(packet.session)
        with self.lock:
            if (
                not self.started
                or not self.config.fire_enabled
                or packet.sequence <= self.fire_sequence
                or packet.captured_at < self.due
            ):
                return
            config, revision = self.config.model_copy(deep=True), self.revision
            self.due = packet.captured_at + 0.5  # Separate 2 Hz budget; no second RTSP capture.
        self.load()
        if not self.detector:
            return
        before = time.perf_counter()
        try:
            boxes = self.detector.detect(packet.frame, config)
            with self.lock:
                if revision != self.revision:
                    return
                self.fire_status, self.fire_error = "running", None
                previous = (
                    self.fire_candidates if packet.captured_at - self.fire_mono <= 1.5 else []
                )
                self.fire_boxes, self.fire_candidates = boxes, []
                used = set()
                for box in boxes:
                    choices = [
                        (iou(box["bbox"], item["bbox"]), i, item)
                        for i, item in enumerate(previous)
                        if i not in used and item["kind"] == box["kind"]
                    ]
                    match = max(choices, default=(0, -1, None), key=lambda item: item[0])
                    old = match[2] if match[0] >= 0.15 else None
                    if old:
                        used.add(match[1])
                    candidate = dict(
                        box,
                        id=old["id"] if old else uuid.uuid4().hex,
                        since=old["since"] if old else packet.captured_at,
                        started_at=old["started_at"] if old else packet.timestamp,
                        hits=old["hits"] + 1 if old else 1,
                        observed_at=packet.timestamp,
                    )
                    candidate["active"] = (
                        candidate["hits"] >= 3
                        and packet.captured_at - candidate["since"] >= config.fire_confirm_seconds
                    )
                    self.fire_candidates.append(candidate)
                    self.remember(candidate, packet.captured_at)
                self.fire_at, self.fire_mono = packet.timestamp, packet.captured_at
                self.fire_sequence = packet.sequence
        except Exception as exc:
            with self.lock:
                self.fire_status, self.fire_error = (
                    "error",
                    "Lỗi xử lý lửa/khói: " + type(exc).__name__,
                )
                self.fire_candidates, self.fire_boxes = [], []
        finally:
            self.fire_ms = (time.perf_counter() - before) * 1000

    def crowd(self, packet, observations):
        self.session(packet.session)
        with self.lock:
            if not self.config.crowd_enabled or packet.sequence <= self.crowd_sequence:
                return
            cfg, region = self.config, self.config.region
            height, width = packet.frame.shape[:2]
            points = []
            for item in observations:  # Only detections observed in THIS frame, never held tracks.
                x1, y1, x2, y2 = item.bbox
                x, y = (x1 + x2) / 2 / width, y2 / height
                if region.x <= x <= region.x + region.w and region.y <= y <= region.y + region.h:
                    points.append(
                        (
                            item.track_id,
                            x,
                            y,
                            {
                                "x": max(0, x1 / width),
                                "y": max(0, y1 / height),
                                "w": min(1, (x2 - x1) / width),
                                "h": min(1, (y2 - y1) / height),
                            },
                        )
                    )
            # A compact group must fit around one member; chains spanning the image do not count.
            clusters = []
            for center in points:
                members = [
                    p
                    for p in points
                    if math.hypot(p[1] - center[1], p[2] - center[2]) <= cfg.crowd_radius
                ]
                ids = frozenset(p[0] for p in members)
                if len(ids) < cfg.crowd_min_people or any(ids <= group[0] for group in clusters):
                    continue
                clusters = [group for group in clusters if not group[0] < ids]
                clusters.append((ids, members))
            previous = self.crowd_candidates if packet.captured_at - self.crowd_mono <= 1.5 else []
            candidates, groups, used = [], [], set()
            for ids, members in clusters:
                xs, ys = [p[3]["x"] for p in members], [p[3]["y"] for p in members]
                box = {
                    "x": min(xs),
                    "y": min(ys),
                    "w": min(1, max(p[3]["x"] + p[3]["w"] for p in members)) - min(xs),
                    "h": min(1, max(p[3]["y"] + p[3]["h"] for p in members)) - min(ys),
                }
                eligible = [
                    (len(ids & old["members"]) / len(ids | old["members"]), i, old)
                    for i, old in enumerate(previous)
                    if i not in used and len(ids & old["members"]) >= cfg.crowd_min_people
                ]
                match = max(eligible, default=(0, -1, None), key=lambda x: x[0])
                old = match[2] if match[0] >= 0.5 else None
                if old:
                    used.add(match[1])
                candidate = {
                    "id": old["id"] if old else uuid.uuid4().hex,
                    "kind": "crowding",
                    "members": ids,
                    "count": len(ids),
                    "bbox": box,
                    "since": old["since"] if old else packet.captured_at,
                    "started_at": old["started_at"] if old else packet.timestamp,
                    "observed_at": packet.timestamp,
                }
                candidate["active"] = packet.captured_at - candidate["since"] >= cfg.crowd_seconds
                candidates.append(candidate)
                self.remember(candidate, packet.captured_at)
                groups.append(
                    {
                        "bbox": box,
                        "count": len(ids),
                        "seconds": round(packet.captured_at - candidate["since"], 1),
                        "active": candidate["active"],
                    }
                )
            self.crowd_candidates, self.groups = candidates, groups
            self.crowd_at, self.crowd_mono = packet.timestamp, packet.captured_at
            self.crowd_sequence = packet.sequence

    def remember(self, item, observed):
        if not item["active"]:
            return
        public = {
            key: copy.deepcopy(value)
            for key, value in item.items()
            if key in {"id", "kind", "count", "confidence", "bbox", "started_at", "observed_at"}
        }
        self.recent_events[item["id"]] = (observed, public)
        # Bounded in-memory outbox spans the Dashboard's two-second polling interval.
        self.recent_events = dict(
            sorted(self.recent_events.items(), key=lambda entry: entry[1][0])[-100:]
        )

    def result(self, online, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            fire_fresh = online and now - self.fire_mono < 3
            crowd_fresh = online and now - self.crowd_mono < 1.5
            self.recent_events = {
                key: value for key, value in self.recent_events.items() if 0 <= now - value[0] < 3
            }
            events = [value[1] for value in self.recent_events.values()] if online else []
            return {
                "version": 1,
                **self.policy(),
                "fire": {
                    "status": "disabled"
                    if not self.config.fire_enabled
                    else "offline"
                    if not online
                    else self.fire_status
                    if fire_fresh or self.fire_status == "error"
                    else "starting",
                    "sampled_at": self.fire_at,
                    "detections": copy.deepcopy(self.fire_boxes) if fire_fresh else [],
                    "model": getattr(self.detector, "model_id", None),
                    "device": getattr(self.detector, "device", "none"),
                    "inference_ms": round(self.fire_ms, 1),
                    "error": self.fire_error,
                },
                "crowd": {
                    "status": "disabled"
                    if not self.config.crowd_enabled
                    else "offline"
                    if not online
                    else "running"
                    if crowd_fresh
                    else "starting",
                    "sampled_at": self.crowd_at,
                    "groups": copy.deepcopy(self.groups) if crowd_fresh else [],
                },
                "events": [
                    {
                        key: copy.deepcopy(value)
                        for key, value in item.items()
                        if key
                        in {
                            "id",
                            "kind",
                            "count",
                            "confidence",
                            "bbox",
                            "started_at",
                            "observed_at",
                        }
                    }
                    for item in events
                ],
            }
