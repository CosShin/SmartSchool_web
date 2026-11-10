from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator
from .config import THRESHOLD_BOUNDS


class ControlCommand(BaseModel):
    relay1: Optional[bool] = None
    relay2: Optional[bool] = None

    @model_validator(mode="after")
    def at_least_one_relay(self):
        if self.relay1 is None and self.relay2 is None:
            raise ValueError("Choose relay1 or relay2")
        return self


class ModeCommand(BaseModel):
    # Only two modes exist; the AUTO logic itself runs on the ESP32.
    mode: Literal["auto", "manual"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=200)


class SpeakerCommand(BaseModel):
    # The ESP32 firmware plays "beep" (200 ms) or "warning" (900 ms).
    speaker: Literal["beep", "warning"] = "warning"


class Threshold(BaseModel):
    value: float
    enabled: bool


class RoomSetting(BaseModel):
    id: Literal["room1", "room2"]
    name: str = Field(min_length=1, max_length=60)
    class_name: str = Field(min_length=1, max_length=60)
    capacity: int = Field(ge=1, le=100)
    floor: str = "Tầng 1"


class CameraSetting(BaseModel):
    quality: Literal["360p", "720p", "1080p"] = "720p"
    overlay: bool = True


class Settings(BaseModel):
    thresholds: Dict[str, Threshold]
    rooms: List[RoomSetting] = Field(min_length=2, max_length=2)
    camera: CameraSetting

    @model_validator(mode="after")
    def valid_settings(self):
        bounds = THRESHOLD_BOUNDS
        if set(self.thresholds) != set(bounds):
            raise ValueError("Four sensor thresholds are required")
        for key, threshold in self.thresholds.items():
            low, high = bounds[key]
            if not low <= threshold.value <= high:
                raise ValueError("Invalid threshold: " + key)
        if {r.id for r in self.rooms} != {"room1", "room2"}:
            raise ValueError("Room IDs must be unique")
        return self
