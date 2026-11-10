from fastapi import APIRouter, HTTPException, Request

from ai.api.dependencies import runtime
from ai.safety.settings import SafetySettings

router = APIRouter(prefix="/api/safety", tags=["Visual safety"])


def monitor(request, room_id):
    if request.client is None or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403, "Hãy cấu hình qua Dashboard.")
    service = runtime(request)
    if room_id != service.settings.room_id:
        raise HTTPException(409, "Phòng này chưa có camera AI được cấu hình.")
    return service.worker.pipeline.safety


@router.get("/{room_id}")
def get_policy(room_id: str, request: Request):
    return monitor(request, room_id).policy()


@router.put("/{room_id}")
def save_policy(room_id: str, body: SafetySettings, request: Request):
    return monitor(request, room_id).configure(body.model_dump())
