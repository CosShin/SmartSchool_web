from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ai.api.dependencies import registration, runtime
from ai.database.models import CameraRegistrationRequest, PersonCreate, WebcamRegistrationRequest
from ai.recognition.face_registration import RegistrationError
from ai.recognition.webcam_registration import EnrollmentConflict, EnrollmentNotFound

router = APIRouter(prefix="/api/faces", tags=["Face Library"])


def webcam_enrollment(request):
    enrollment = runtime(request).webcam_registration
    if enrollment is None:
        raise HTTPException(503, "Face Library chua san sang")
    return enrollment


def camera_enrollment(request, room_id):
    # Dashboard is the authenticated boundary; these new capture endpoints are local IPC only.
    if request.client is None or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403, "Hãy đăng ký khuôn mặt qua Dashboard.")
    service = runtime(request)
    if room_id != service.settings.room_id:
        raise HTTPException(409, "Phòng này chưa có camera AI được cấu hình.")
    return webcam_enrollment(request)


@router.post("/register-camera", status_code=202)
def register_camera(body: CameraRegistrationRequest, request: Request):
    enrollment = camera_enrollment(request, body.room_id)
    target = WebcamRegistrationRequest(name=body.name, student_code=body.student_code,
                                       samples=body.samples, replace_existing=False)
    try:
        return enrollment.start(target, allow_rtsp=True, room_id=body.room_id)
    except EnrollmentConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/camera/status")
def camera_status(request: Request, room_id: str,
                  job_id: str = Query(pattern=r"^[0-9a-f]{32}$")):
    try:
        return camera_enrollment(request, room_id).status(job_id)
    except EnrollmentNotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/camera")
def cancel_camera(request: Request, room_id: str,
                  job_id: str = Query(pattern=r"^[0-9a-f]{32}$")):
    enrollment = camera_enrollment(request, room_id)
    try:
        if not enrollment.cancel(job_id):
            status = enrollment.status(job_id)
            if status["state"] in {"completed", "failed", "cancelled"}:
                return status
            raise HTTPException(409, "Đang lưu khuôn mặt. Hãy chờ hoàn tất.")
        return enrollment.status(job_id)
    except EnrollmentNotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/register-webcam", status_code=202)
def register_webcam(body: WebcamRegistrationRequest, request: Request):
    try:
        return webcam_enrollment(request).start(body)
    except EnrollmentConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/webcam/status")
def webcam_status(request: Request):
    return webcam_enrollment(request).status()


@router.delete("/webcam")
def cancel_webcam(request: Request):
    enrollment = webcam_enrollment(request)
    if not enrollment.cancel():
        raise HTTPException(409, "Khong co luot chup dang chay hoac dang luu du lieu")
    return enrollment.status()


@router.post("/register")
async def register(request: Request, name: Annotated[str, Form()],
                   student_code: Annotated[str, Form()], photos: list[UploadFile]):
    try:
        person = PersonCreate(name=name, student_code=student_code)
        if not 3 <= len(photos) <= 10:
            raise RegistrationError("Provide 3–10 photos", [])
        cfg = runtime(request).settings
        contents = []
        for photo in photos:
            contents.append((photo.filename or "photo", await photo.read(cfg.max_photo_bytes + 1)))
        return await run_in_threadpool(
            registration(request).register, person.name, person.student_code, contents
        )
    finally:
        for photo in photos:
            await photo.close()


@router.delete("/{person_id}")
def delete_faces(person_id: int, request: Request):
    if not registration(request).delete(person_id):
        raise HTTPException(404, "Person not found")
    return {"success": True}
