"""Environment configuration; paths are anchored to the project, not the shell's cwd."""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    room_id: str = Field(default="room1", min_length=1)
    camera_mode: Literal["webcam", "rtsp"] = "webcam"
    webcam_id: int = Field(default=0, ge=0)
    rtsp_url: str = ""
    rtsp_transport: Literal["tcp", "udp"] = "tcp"
    webcam_backend: Literal["auto", "dshow", "msmf", "any"] = "auto"
    camera_width: int = Field(default=1280, ge=1)
    camera_height: int = Field(default=720, ge=1)
    camera_fps: float = Field(default=30, gt=0, le=240)
    camera_open_timeout_ms: int = Field(default=3000, ge=100)
    camera_read_timeout_ms: int = Field(default=3000, ge=100)
    camera_stale_seconds: float = Field(default=3, gt=0)
    reconnect_delays: tuple[float, ...] = (2, 5, 10)
    yolo_model: str = "yolo11n.pt"
    person_confidence: float = Field(default=0.4, gt=0, le=1)
    track_low_confidence: float = Field(default=0.1, gt=0, le=1)
    track_match_threshold: float = Field(default=0.8, gt=0, le=1)
    yolo_image_size: int = Field(default=640, ge=32, multiple_of=32)
    yolo_fps: float = Field(default=10, gt=0, le=120)
    track_timeout_seconds: float = Field(default=2, gt=0)
    device: Literal["auto", "cpu", "cuda"] = "auto"
    debug_view: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    enable_face_recognition: bool = True
    face_model: str = "buffalo_l"
    face_model_root: Path | None = None
    face_match_threshold: float = Field(default=0.45, ge=-1, le=1)
    face_recognition_fps: float = Field(default=3, gt=0, le=30)
    face_detection_confidence: float = Field(default=0.5, gt=0, le=1)
    face_liveness_threshold: float = Field(default=0.8, gt=0, le=1)
    face_cache_seconds: float = Field(default=1, gt=0)
    face_confirm_frames: int = Field(default=2, ge=1, le=10)
    face_confirm_threshold: float = Field(default=0.50, ge=-1, le=1)
    face_keep_threshold: float = Field(default=0.30, ge=-1, le=1)
    face_anchor_threshold: float = Field(default=0.60, ge=0, le=1)
    face_reject_threshold: float = Field(default=0.25, ge=-1, le=1)
    face_match_margin: float = Field(default=0.06, ge=0, le=1)
    face_identity_hold_seconds: float = Field(default=2, gt=0, le=10)
    web_result_fps: float = Field(default=5, gt=0, le=30)
    face_event_cooldown: float = Field(default=10, gt=0)
    unknown_event_cooldown: float = Field(default=30, gt=0)
    save_face_snapshots: bool = False
    save_unknown_snapshots: bool = False
    enable_entry_exit_counting: bool = False
    ai_host: str = "0.0.0.0"
    ai_port: int = Field(default=8100, ge=1, le=65535)
    data_dir: Path = PROJECT_ROOT / "ai" / "data"
    max_photo_bytes: int = Field(default=8 * 1024 * 1024, ge=1024)
    max_photo_pixels: int = Field(default=20_000_000, ge=1024)
    cors_origins: tuple[str, ...] = ()
    dashboard_whep_url: str = "http://127.0.0.1:8889/classroom1/whep"
    webcam_registration_interval: float = Field(default=1.0, gt=0)
    webcam_registration_timeout: float = Field(default=40.0, gt=0)
    webcam_registration_countdown: float = Field(default=3.0, ge=0)
    webcam_registration_min_face_size: int = Field(default=80, ge=16)
    webcam_registration_consistency: float = Field(default=0.55, ge=0, le=1)

    @field_validator("face_model_root", mode="before")
    @classmethod
    def empty_model_root(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_settings(self):
        if not self.dashboard_whep_url.startswith(("http://", "https://")):
            raise ValueError("DASHBOARD_WHEP_URL must be an HTTP(S) WHEP URL")
        if not self.data_dir.is_absolute():
            self.data_dir = PROJECT_ROOT / self.data_dir
        if self.face_model_root and not self.face_model_root.is_absolute():
            self.face_model_root = PROJECT_ROOT / self.face_model_root
        if self.enable_entry_exit_counting:
            raise ValueError(
                "Entry/exit line counting is reserved; keep it disabled in this version"
            )
        if self.camera_mode == "rtsp" and not self.rtsp_url.startswith(("rtsp://", "rtsps://")):
            raise ValueError("CAMERA_MODE=rtsp requires RTSP_URL beginning with rtsp(s)://")
        if not self.reconnect_delays or any(delay <= 0 for delay in self.reconnect_delays):
            raise ValueError("RECONNECT_DELAYS must contain positive seconds")
        if self.track_low_confidence >= self.person_confidence:
            raise ValueError("TRACK_LOW_CONFIDENCE must be less than PERSON_CONFIDENCE")
        return self

    @property
    def camera_source(self) -> int | str:
        return self.webcam_id if self.camera_mode == "webcam" else self.rtsp_url

    @property
    def model_path(self) -> Path:
        path = Path(self.yolo_model)
        if path.is_absolute():
            return path
        if path.parent == Path("."):
            return self.data_dir / "models" / path
        return PROJECT_ROOT / path
