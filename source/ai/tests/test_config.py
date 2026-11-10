from pathlib import Path

import pytest
from pydantic import ValidationError

from ai.config import PROJECT_ROOT, Settings


def test_environment_switches_camera_without_code_changes(monkeypatch):
    monkeypatch.setenv("CAMERA_MODE", "rtsp")
    monkeypatch.setenv("RTSP_URL", "rtsp://localhost:8554/classroom1")
    cfg = Settings(_env_file=None)
    assert cfg.camera_source == "rtsp://localhost:8554/classroom1"
    assert cfg.model_path == PROJECT_ROOT / "ai/data/models/yolo11n.pt"


@pytest.mark.parametrize("overrides", [
    {"camera_mode": "rtsp", "rtsp_url": ""},
    {"yolo_fps": 0},
    {"track_timeout_seconds": -1},
    {"track_low_confidence": 0.5, "person_confidence": 0.4},
    {"reconnect_delays": ()},
    {"reconnect_delays": (2, 0)},
])
def test_invalid_runtime_configuration_is_rejected(overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)


def test_explicit_model_path_is_preserved():
    path = Path("D:/models/classroom.pt")
    assert Settings(_env_file=None, yolo_model=str(path)).model_path == path


def test_example_env_uses_default_face_model_cache():
    cfg = Settings(_env_file=PROJECT_ROOT / ".env.example")
    assert cfg.face_model_root is None
    assert cfg.rtsp_transport == "tcp"
