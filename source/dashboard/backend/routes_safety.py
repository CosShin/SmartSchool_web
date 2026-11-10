from fastapi import APIRouter, HTTPException, Request

from . import config
from .safety_models import SafetySettings
from .services import room_service, safety_service

router = APIRouter(prefix="/api/rooms", tags=["Visual safety"])


def require_camera(room_id):
    if room_service.get_room(room_id) is None:
        raise HTTPException(404, "Không tìm thấy phòng học.")
    if config.MOCK_MODE:
        raise HTTPException(503, "Cấu hình này dùng cho camera thật.")


@router.get("/{room_id}/safety")
def get_policy(room_id: str):
    require_camera(room_id)
    return safety_service.exchange(room_id)


@router.put("/{room_id}/safety")
def save_policy(room_id: str, body: SafetySettings, request: Request):
    if request.state.user["role"] != "admin":
        raise HTTPException(403, "Chỉ quản trị viên được thay đổi cấu hình camera AI.")
    require_camera(room_id)
    saved = safety_service.exchange(room_id, body)
    room_service.record_event(room_id, "camera_safety_config", "dashboard", user=request.state.user["username"], settings=saved["settings"])
    return saved
