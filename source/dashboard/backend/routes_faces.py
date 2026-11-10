"""Admin-only enrollment initiated explicitly from the dashboard camera view."""
from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import config
from .services import face_enrollment_service, room_service

router = APIRouter(prefix="/api/rooms", tags=["Face enrollment"])


class EnrollmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    student_code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

    @field_validator("name", "student_code", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value


def require_enrollment(request, room_id):
    if request.state.user["role"] != "admin":
        raise HTTPException(403, "Chỉ quản trị viên được đăng ký khuôn mặt.")
    if config.MOCK_MODE:
        raise HTTPException(503, "Đăng ký khuôn mặt chỉ dùng với camera thật.")
    if room_service.get_room(room_id) is None:
        raise HTTPException(404, "Không tìm thấy phòng học.")


@router.post("/{room_id}/face-enrollments", status_code=202)
def start(room_id: str, body: EnrollmentRequest, request: Request):
    require_enrollment(request, room_id)
    return face_enrollment_service.start(room_id, body.name, body.student_code)


@router.get("/{room_id}/face-enrollments/{job_id}")
def status(room_id: str, request: Request,
           job_id: str = Path(pattern=r"^[0-9a-f]{32}$")):
    require_enrollment(request, room_id)
    return face_enrollment_service.status(room_id, job_id)


@router.delete("/{room_id}/face-enrollments/{job_id}")
def cancel(room_id: str, request: Request,
           job_id: str = Path(pattern=r"^[0-9a-f]{32}$")):
    require_enrollment(request, room_id)
    return face_enrollment_service.status(room_id, job_id, cancel=True)
