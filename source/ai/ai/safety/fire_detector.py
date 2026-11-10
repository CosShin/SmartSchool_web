"""Pinned ONNX artifact only: no pickle checkpoints or downloaded Python code."""

import ast
import hashlib
import json

import cv2
import numpy as np


class FireDetector:
    def __init__(self, model_path, device="auto"):
        import onnxruntime as ort
        import torch  # Preload CUDA/cuDNN DLLs on Windows before constructing ORT sessions.

        manifest = json.loads(model_path.with_name("fire-model-manifest.json").read_text("utf-8"))
        digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
        if (
            digest != "06f04aa1b88da777bb4c61763c29c795383ba8726f2330ce9609d9b20b2398a2"
            or digest != manifest["sha256"]
        ):
            raise ValueError("Fire model checksum mismatch")
        available = ort.get_available_providers()
        if device != "cpu" and torch.cuda.is_available() and hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
        providers = (
            [
                ("CUDAExecutionProvider", {"cudnn_conv_algo_search": "HEURISTIC"}),
                "CPUExecutionProvider",
            ]
            if device != "cpu"
            and torch.cuda.is_available()
            and "CUDAExecutionProvider" in available
            else ["CPUExecutionProvider"]
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(model_path), sess_options=options, providers=providers
        )
        self.input = self.session.get_inputs()[0]
        self.size = int(self.input.shape[-1])
        if self.input.shape != [1, 3, self.size, self.size] or self.size > 1280:
            raise ValueError("Unexpected fire model input")
        names = ast.literal_eval(self.session.get_modelmeta().custom_metadata_map["names"])
        self.names = {int(k): str(v).lower() for k, v in names.items()}
        if set(self.names.values()) != {"fire", "smoke"}:
            raise ValueError("Fire model must have exactly fire and smoke classes")
        self.device = "cuda" if "CUDAExecutionProvider" in self.session.get_providers() else "cpu"
        self.model_id = "fire-smoke-onnx:" + digest[:12]

    def detect(self, frame, config):
        height, width = frame.shape[:2]
        ratio = min(self.size / width, self.size / height)
        rw, rh = round(width * ratio), round(height * ratio)
        left, top = (self.size - rw) // 2, (self.size - rh) // 2
        image = np.full((self.size, self.size, 3), 114, np.uint8)
        image[top : top + rh, left : left + rw] = cv2.resize(frame, (rw, rh))
        tensor = (
            np.ascontiguousarray(image[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255
        )
        try:
            output = self.session.run(None, {self.input.name: tensor})[0]
        except Exception:
            if self.device != "cuda":
                raise
            self.session.set_providers(["CPUExecutionProvider"])
            self.device = "cpu"
            output = self.session.run(None, {self.input.name: tensor})[0]
        rows = output[0].T
        if rows.shape[1] != 6:
            raise ValueError("Unexpected fire model output")
        found = []
        for class_id, kind in self.names.items():
            threshold = config.fire_confidence if kind == "fire" else config.smoke_confidence
            candidates = rows[rows[:, 4 + class_id] >= threshold]
            boxes, scores = [], []
            for row in candidates:
                if not np.isfinite(row).all():
                    continue
                cx, cy, bw, bh = row[:4]
                x1, y1 = np.clip(
                    [(cx - bw / 2 - left) / ratio, (cy - bh / 2 - top) / ratio],
                    [0, 0],
                    [width, height],
                )
                x2, y2 = np.clip(
                    [(cx + bw / 2 - left) / ratio, (cy + bh / 2 - top) / ratio],
                    [0, 0],
                    [width, height],
                )
                if x2 <= x1 or y2 <= y1:
                    continue
                boxes.append([float(x1), float(y1), float(x2 - x1), float(y2 - y1)])
                scores.append(float(row[4 + class_id]))
            indices = cv2.dnn.NMSBoxes(boxes, scores, threshold, 0.45)
            for index in np.asarray(indices).reshape(-1)[:20]:
                x, y, w, h = boxes[int(index)]
                found.append(
                    {
                        "kind": kind,
                        "confidence": scores[int(index)],
                        "bbox": {"x": x / width, "y": y / height, "w": w / width, "h": h / height},
                    }
                )
        return found
