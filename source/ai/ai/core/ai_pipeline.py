"""Room-scoped detection, tracking, recognition and event worker."""

import logging
import threading
import time
from typing import TYPE_CHECKING, Literal

from ai.config import Settings
from ai.core.frame_buffer import FramePacket
from ai.core.result_manager import ResultManager
from ai.core.video_stream import VideoStream
from ai.detection.people_counter import PeopleCounter
from ai.recognition.face_stabilizer import FaceStabilizer
from ai.recognition.liveness import MODEL_ID, fresh_live, verified_identity
from ai.safety.monitor import SafetyMonitor
from ai.utils.performance import PerformanceMonitor

if TYPE_CHECKING:
    from ai.detection.person_detector import PersonDetector
    from ai.detection.person_tracker import PersonTracker
    from ai.recognition.face_recognizer import FaceRecognizer

Stage = Literal["camera", "detection", "tracking", "counting"]
log = logging.getLogger(__name__)


class AIPipeline:
    def __init__(self, settings: Settings, stage: Stage = "counting") -> None:
        self.settings = settings
        self.stage = stage
        self.detector: PersonDetector | None = None
        self.tracker: PersonTracker | None = None
        self.counter = PeopleCounter(settings.track_timeout_seconds)
        self.performance = PerformanceMonitor()
        self.session = -1
        self.sequence = -1
        self.frame_shape = (0, 0)
        self.frame_timestamp: float | None = None
        self.detections: list[dict] = []
        self.yolo_ms = 0.0
        self.processing_ms = 0.0
        self.processed_frames = 0
        self.skipped_frames = 0
        self.errors = 0
        self.status = "disabled" if stage == "camera" else "starting"
        self.last_error: str | None = None
        self._retry_after = 0.0
        self.face_recognizer: FaceRecognizer | None = None
        self.face_status = "disabled"
        self.face_ms = 0.0
        self.face_errors = 0
        self.face_error: str | None = None
        self.unassociated_faces = 0
        self._face_due = 0.0
        self.face_stabilizer = FaceStabilizer(settings)
        self._gallery_generation = -1
        self._loaded = False
        self.safety = SafetyMonitor(settings)

    def load(self) -> None:
        if self.stage == "camera" or self._loaded:
            return
        self._loaded = True
        self.safety.start()
        try:
            from ai.detection.person_detector import PersonDetector
            from ai.detection.person_tracker import PersonTracker

            self.detector = PersonDetector(self.settings)
            if self.stage in ("tracking", "counting"):
                self.tracker = PersonTracker(self.settings)
            self.status = "running"
        except Exception as exc:
            self.status = "error"
            self.last_error = f"Model initialization failed: {type(exc).__name__}"
            self.errors += 1
            log.exception("YOLO/tracker initialization failed; camera capture remains available")

    def process(self, packet: FramePacket) -> None:
        start = time.perf_counter()
        if packet.session != self.session:
            self.counter.reset()
            self.face_stabilizer.reset()
            if self.tracker:
                self.tracker.reset()
            self.session = packet.session
        if self.sequence >= 0:
            self.skipped_frames += max(0, packet.sequence - self.sequence - 1)
        self.sequence = packet.sequence
        self.frame_timestamp = packet.timestamp
        self.frame_shape = packet.frame.shape[:2]
        self.safety.fire(packet)
        if not self.detector or time.monotonic() < self._retry_after:
            return
        try:
            before = time.perf_counter()
            boxes = self.detector.detect(packet.frame)
            self.yolo_ms = (time.perf_counter() - before) * 1000
            self.detections = [
                {"bbox_pixels": [float(v) for v in box], "person_confidence": float(conf)}
                for box, conf in zip(boxes.xyxy, boxes.conf, strict=True)
                if conf >= self.settings.person_confidence
            ]
            if self.tracker:
                observations = self.tracker.update(boxes, packet.captured_at)
                self.counter.update(observations, packet.captured_at, packet.sequence)
                self.counter.retain(self.tracker.retained_track_ids)
                self.safety.crowd(packet, observations)
                self._recognize(packet, observations)
            self.processed_frames += 1
            self.status = "running"
            self.last_error = None
        except Exception as exc:
            self.status = "error"
            self.errors += 1
            self.last_error = f"Inference failed: {type(exc).__name__}"
            self._retry_after = time.monotonic() + 5
            self.detections = []
            log.exception("AI frame failed; pausing inference for 5s; capture continues")
        finally:
            self.processing_ms = (time.perf_counter() - start) * 1000

    def _recognize(self, packet, observations) -> None:
        if not self.face_recognizer or time.monotonic() < self._face_due:
            return
        before = time.perf_counter()
        try:
            self._sync_gallery()
            generation = self._gallery_generation
            matches, self.unassociated_faces = self.face_recognizer.recognize(
                packet.frame, observations
            )
            if self.face_recognizer.gallery.generation != generation:
                self._sync_gallery()
                return  # a privacy deletion/rename raced with inference; discard that pass
            for observation in observations:
                face = matches.get(observation.track_id)
                if face:
                    face.payload.update(frame_sequence=packet.sequence, matched_at=packet.timestamp)
                self.face_stabilizer.observe(observation.track_id, face, packet.captured_at)
            self.face_status = "running"
            self.face_error = None
            self._face_due = time.monotonic() + 1 / self.settings.face_recognition_fps
        except Exception as exc:
            self.face_errors += 1
            self.face_status = "error"
            self.face_error = f"Face inference failed: {type(exc).__name__}"
            self.face_stabilizer.reset()
            self._face_due = time.monotonic() + 5
            log.exception("Face inference failed; person detection continues")
        finally:
            self.face_ms = (time.perf_counter() - before) * 1000

    def _sync_gallery(self) -> None:
        if self.face_recognizer:
            generation = self.face_recognizer.gallery.generation
            if generation != self._gallery_generation:
                self.face_stabilizer.reset()
                self._gallery_generation = generation

    def result(self, camera_status: dict) -> dict:
        now = time.monotonic()
        self._sync_gallery()
        active = self.counter.active(now)
        live_ids = {p.observation.track_id for p in active}
        self.face_stabilizer.retain(live_ids)
        height, width = self.frame_shape
        people = []
        if width and height:
            for person in active:
                obs = person.observation
                x1, y1, x2, y2 = obs.bbox
                x1, x2 = sorted((max(0., min(width, x1)), max(0., min(width, x2))))
                y1, y2 = sorted((max(0., min(height, y1)), max(0., min(height, y2))))
                people.append({
                    "track_id": obs.track_id,
                    "bbox": {"x": x1 / width, "y": y1 / height,
                             "w": (x2 - x1) / width, "h": (y2 - y1) / height},
                    "bbox_pixels": [x1, y1, x2, y2],
                    "person_confidence": obs.confidence,
                    "observed": person.frame_sequence == self.sequence,
                    "seconds_since_seen": round(max(0, now - person.last_seen), 3),
                    "face": self.face_stabilizer.face(obs.track_id, now) or {
                        "detected": False, "name": None, "person_id": None,
                        "similarity": None,
                        "status": "not_detected" if self.face_recognizer else "not_processed",
                    },
                })
        device = self.detector.device if self.detector else "none"
        wall_time = time.time()
        recognized = sum(verified_identity(p["face"], wall_time, self.settings.face_cache_seconds)
                         and p["observed"] for p in people)
        unknown = sum(p["face"]["status"] == "unknown" for p in people)
        return {
            "room_id": self.settings.room_id,
            "timestamp": time.time(),
            "frame_timestamp": self.frame_timestamp,
            "frame_sequence": self.sequence,
            "face_library_generation": self._gallery_generation,
            "frame_size": {"width": width, "height": height},
            "camera": camera_status,
            "safety": self.safety.result(camera_status.get("online") is True),
            "ai": {"yolo": self.status, "face_recognition": self.face_status},
            "liveness": {"enabled": self.settings.enable_face_recognition,
                         "status": self.face_status, "model": MODEL_ID,
                         "threshold": self.settings.face_liveness_threshold,
                         "live_count": sum(fresh_live(p["face"], wall_time,
                                                      self.settings.face_cache_seconds)
                                           for p in people),
                         "spoof_count": sum(p["face"]["status"] == "spoof" for p in people),
                         "inconclusive_count": sum(p["face"]["status"] == "liveness_rejected"
                                                   for p in people)},
            "people_count": len(people),
            "recognized_count": recognized,
            "unknown_count": unknown,
            "unrecognized_count": len(people) - recognized - unknown,
            "unassociated_faces_count": self.unassociated_faces,
            "people": people,
            "detections": self.detections if self.stage == "detection" else [],
            "performance": {
                "yolo_inference_ms": round(self.yolo_ms, 2),
                "total_processing_ms": round(self.processing_ms, 2),
                "face_inference_ms": round(self.face_ms, 2),
                "face_errors": self.face_errors,
                "face_device": (self.face_recognizer.detector.device
                                if self.face_recognizer else "none"),
                "device": device,
                "processed_frames": self.processed_frames,
                "skipped_frames": self.skipped_frames,
                "errors": self.errors,
                **self.performance.sample(device),
            },
            "error": self.last_error,
            "face_error": self.face_error,
        }


class CameraWorker:
    def __init__(self, settings: Settings, stage: Stage = "counting") -> None:
        self.settings = settings
        self.stream = VideoStream(settings)
        self.pipeline = AIPipeline(settings, stage)
        self.results = ResultManager()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.event_manager = None

    def start(self) -> "CameraWorker":
        if self._thread and self._thread.is_alive():
            return self
        if self._stop.is_set():
            raise RuntimeError("Create a new CameraWorker after stopping it")
        self.pipeline.load()
        self.stream.start()
        self.results.publish(self.pipeline.result(self.stream.status()))
        self._thread = threading.Thread(
            target=self._run, name=f"ai-{self.settings.room_id}", daemon=True
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self.stream.stop()
        if self._thread:
            self._thread.join(timeout=10)
            if self._thread.is_alive():
                log.warning("Inference is still finishing; worker will exit with process")

    def _run(self) -> None:
        next_inference = 0.0
        sequence = -1
        interval = 1 / self.settings.yolo_fps
        while not self._stop.is_set():
            now = time.monotonic()
            packet = self.stream.buffer.latest(sequence)
            if packet and now >= next_inference:
                if now - packet.captured_at < self.settings.camera_stale_seconds:
                    self.pipeline.process(packet)
                    sequence = packet.sequence
                # No catch-up burst: an overdue inference simply drops old frames.
                next_inference = max(now + interval, time.monotonic())
            result = self.pipeline.result(self.stream.status())
            self.results.publish(result)
            if self.event_manager:
                try:
                    # A snapshot is only taken from the exact frame which produced its face bbox.
                    frame = (packet.frame if packet and packet.sequence == self.pipeline.sequence
                             else None)
                    self.event_manager.process(result, frame)
                except Exception:
                    log.exception("Event processing failed; inference continues")
            self._stop.wait(0.02)
