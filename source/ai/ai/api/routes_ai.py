from fastapi import APIRouter, Query, Request

from ai.api.dependencies import database, runtime

router = APIRouter(prefix="/api", tags=["AI"])


@router.get("/ai/results")
def results(request: Request):
    return runtime(request).results()


@router.get("/ai/status")
def status(request: Request):
    service = runtime(request)
    result = service.results()
    performance = result["performance"]
    running = (result["camera"]["online"] and result["ai"]["yolo"] == "running"
               and result["ai"]["face_recognition"] in {"running", "disabled"}
               and service.database is not None and not service.database_error)
    return {
        "room_id": result["room_id"], "camera_online": result["camera"]["online"],
        "fps": result["camera"]["fps"], "people_count": result["people_count"],
        "yolo_inference_ms": performance["yolo_inference_ms"],
        "face_inference_ms": performance["face_inference_ms"],
        "device": performance["device"], "face_device": performance["face_device"],
        "status": "running" if running else "degraded",
        "ai": result["ai"], "performance": performance,
        "database_available": service.database is not None,
        "error": result.get("error"), "face_error": result.get("face_error"),
    }


@router.get("/events")
def events(request: Request, limit: int = Query(100, ge=1, le=500),
           offset: int = Query(0, ge=0), room_id: str | None = None):
    database(request)
    return runtime(request).events.history(limit, offset, room_id)


@router.delete("/events")
def delete_events(request: Request, room_id: str | None = None,
                  person_id: int | None = Query(None, ge=1)):
    database(request)
    count = runtime(request).events.delete_history(room_id, person_id)
    return {"success": True, "deleted_ai_events": count}
