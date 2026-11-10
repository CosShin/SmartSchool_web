import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Region(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    x: float = Field(default=0, ge=0, le=1)
    y: float = Field(default=0, ge=0, le=1)
    w: float = Field(default=1, ge=0.05, le=1)
    h: float = Field(default=1, ge=0.05, le=1)

    @model_validator(mode="after")
    def inside(self):
        if self.x + self.w > 1.000001 or self.y + self.h > 1.000001:
            raise ValueError("Vùng theo dõi phải nằm trong khung hình.")
        return self


class SafetySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    fire_enabled: bool = True
    fire_confidence: float = Field(default=0.5, ge=0.25, le=0.95)
    smoke_confidence: float = Field(default=0.6, ge=0.25, le=0.95)
    fire_confirm_seconds: float = Field(default=2, ge=0.5, le=10)
    crowd_enabled: bool = True
    crowd_min_people: int = Field(default=4, ge=2, le=50)
    crowd_seconds: float = Field(default=10, ge=3, le=120)
    crowd_radius: float = Field(default=0.22, ge=0.05, le=0.5)
    region: Region = Field(default_factory=Region)


def read_settings(path: Path) -> SafetySettings:
    return (
        SafetySettings.model_validate(json.loads(path.read_text("utf-8")))
        if path.exists()
        else SafetySettings()
    )
