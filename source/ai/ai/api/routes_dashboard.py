from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from ai.config import PROJECT_ROOT

router = APIRouter(tags=["Dashboard test"])
WEB_ROOT = PROJECT_ROOT / "ai" / "web" / "dist"


@router.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(WEB_ROOT / "index.html")


@router.get("/api/dashboard/config")
def config(request: Request):
    settings = request.app.state.runtime.settings
    return {"room_id": settings.room_id, "whep_url": settings.dashboard_whep_url,
            "metadata_path": "/ws/ai"}
