"""One pretrained YOLO instance per camera worker; person class only."""

import logging

import numpy as np
import torch
from ultralytics import YOLO

from ai.config import Settings

log = logging.getLogger(__name__)


class PersonDetector:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.device = "cuda" if settings.device != "cpu" and torch.cuda.is_available() else "cpu"
        if settings.device == "cuda" and self.device == "cpu":
            log.warning("CUDA requested but unavailable; falling back to CPU")
        self.model = YOLO(str(settings.model_path), task="detect")
        try:
            self.model.to(self.device)
        except Exception:
            if self.device != "cuda":
                raise
            log.exception("CUDA initialization failed; falling back to CPU")
            self.device = "cpu"
            self.model.to("cpu")
        log.info("YOLO loaded: %s | AI Device: %s", settings.model_path.name, self.device.upper())

    def detect(self, frame: np.ndarray):
        try:
            return self._predict(frame)
        except Exception:
            if self.device != "cuda":
                raise
            log.exception("CUDA inference failed; retrying this frame on CPU")
            self.device = "cpu"
            self.model.to("cpu")
            torch.cuda.empty_cache()
            return self._predict(frame)

    def _predict(self, frame: np.ndarray):
        result = self.model.predict(
            source=frame,
            classes=[0],
            # Low-score boxes let ByteTrack rescue an existing track. New tracks require
            # PERSON_CONFIDENCE, enforced by PersonTracker, not this low-pass filter.
            conf=self.settings.track_low_confidence,
            imgsz=self.settings.yolo_image_size,
            device=self.device,
            verbose=False,
        )[0]
        return result.boxes.cpu().numpy()
