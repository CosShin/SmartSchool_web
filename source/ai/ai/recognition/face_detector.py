"""Shared, serialized InsightFace inference; no model load inside an API request."""

import logging
import threading
from dataclasses import dataclass

import numpy as np

from ai.config import Settings
from ai.recognition.liveness import MODEL_SHA256, decision, passed

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DetectedFace:
    bbox: tuple[float, float, float, float]
    embedding: np.ndarray | None
    confidence: float
    liveness: dict | None = None


def normalize(vector: np.ndarray) -> np.ndarray:
    vector = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if vector.size != 512 or not np.isfinite(vector).all() or not np.isfinite(norm) or norm < 1e-12:
        raise ValueError("Expected a finite nonzero 512-dimensional embedding")
    return vector / norm


class FaceDetector:
    def __init__(self, settings: Settings) -> None:
        # Importing torch first preloads its CUDA/cuDNN DLLs for ONNX Runtime on Windows.
        import onnxruntime as ort
        import torch
        from insightface.addons import ADDON_CATALOG
        from insightface.app import FaceAnalysis

        if ADDON_CATALOG["liveness"].sha256 != MODEL_SHA256:
            raise RuntimeError("Unvalidated liveness model version")

        self._lock = threading.Lock()
        self.liveness_threshold = settings.face_liveness_threshold
        gpu = (settings.device != "cpu" and torch.cuda.is_available()
               and "CUDAExecutionProvider" in ort.get_available_providers())
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if gpu else [
            "CPUExecutionProvider"
        ]
        kwargs = dict(name=settings.face_model,
                      root=str(settings.face_model_root or settings.data_dir),
                      allowed_modules=["detection", "recognition"],
                      addons=["liveness"], liveness_mode="normal",
                      liveness_threshold=self.liveness_threshold)
        try:
            self._app = FaceAnalysis(**kwargs, providers=providers)
            self._app.prepare(ctx_id=0 if gpu else -1, det_size=(640, 640),
                              det_thresh=settings.face_detection_confidence)
        except Exception:
            if not gpu:
                raise
            log.exception("InsightFace CUDA initialization failed; trying CPU")
            self._app = FaceAnalysis(**kwargs, providers=["CPUExecutionProvider"])
            self._app.prepare(ctx_id=-1, det_size=(640, 640),
                              det_thresh=settings.face_detection_confidence)
        if "liveness" not in self._app.addons:
            raise RuntimeError("Liveness addon must be active before recognition")
        actual = [model.session.get_providers() for model in
                  [*self._app.models.values(), *self._app.addons.values()]]
        self.device = "cuda" if all("CUDAExecutionProvider" in p for p in actual) else "cpu"
        log.info("InsightFace loaded: %s | Device: %s", settings.face_model, self.device.upper())

    def detect(self, image: np.ndarray) -> list[DetectedFace]:
        with self._lock:
            try:
                faces = self._app.get(image)
            except Exception:
                if self.device != "cuda":
                    raise
                log.exception("InsightFace CUDA inference failed; falling back to CPU")
                for model in [*self._app.models.values(), *self._app.addons.values()]:
                    model.session.set_providers(["CPUExecutionProvider"])
                self.device = "cpu"
                faces = self._app.get(image)
        detected = []
        for face in faces:
            pad = decision(getattr(face, "liveness", None), self.liveness_threshold)
            # SDK normal mode skips ArcFace for rejected inputs. Recheck before exposing vectors.
            embedding = normalize(face.embedding) if passed(pad) else None
            detected.append(DetectedFace(tuple(float(v) for v in face.bbox), embedding,
                                         float(face.det_score), pad))
        return detected
