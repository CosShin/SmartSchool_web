"""Lightweight process measurements; CUDA utilization is optional and best effort."""

import os
import time

import psutil


class PerformanceMonitor:
    def __init__(self) -> None:
        self._process = psutil.Process(os.getpid())
        self._process.cpu_percent(None)
        self._sampled_at = 0.0
        self._cached: dict = {}

    def sample(self, device: str = "cpu") -> dict:
        now = time.monotonic()
        if now - self._sampled_at < 1:
            return self._cached.copy()
        self._sampled_at = now
        data = {
            "process_cpu_percent": self._process.cpu_percent(None),
            "process_ram_mb": round(self._process.memory_info().rss / 1024**2, 1),
            "system_cpu_percent": psutil.cpu_percent(None),
            "gpu_utilization_percent": None,
            "gpu_memory_allocated_mb": None,
        }
        if device == "cuda":
            import torch

            data["gpu_memory_allocated_mb"] = round(torch.cuda.memory_allocated() / 1024**2, 1)
            try:
                data["gpu_utilization_percent"] = torch.cuda.utilization()
            except Exception:
                pass  # NVML is optional. Do not claim zero utilization if unavailable.
        self._cached = data
        return data.copy()
