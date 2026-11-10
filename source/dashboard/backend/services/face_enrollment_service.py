"""Room-bound, metadata-only bridge to the AI's shared-camera enrollment job."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException

from .. import config

PUBLIC_FIELDS = ("job_id", "room_id", "state", "hint", "message", "captured", "target_samples",
                 "liveness", "countdown_until", "expires_at")


def exchange(method, path, body=None):
    if not config.AI_SERVICE_URL:
        raise HTTPException(503, "Dịch vụ AI chưa được cấu hình.")
    payload = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(config.AI_SERVICE_URL + path, data=payload,
                                     method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            data = json.loads(error.read())
        except (ValueError, OSError):
            data = {}
        detail = data.get("detail")
        if error.code in {404, 409} and isinstance(detail, str):
            raise HTTPException(error.code, detail) from error
        raise HTTPException(503, "AI chưa sẵn sàng đăng ký khuôn mặt. Hãy thử lại.") from error
    except (OSError, ValueError) as error:
        raise HTTPException(503, "Mất kết nối với AI. Hãy kiểm tra trạng thái trước khi thử lại.") from error


def public_state(data, room_id, job_id=None):
    if (not isinstance(data, dict) or data.get("room_id") != room_id
            or not isinstance(data.get("job_id"), str)
            or not re.fullmatch(r"[0-9a-f]{32}", data["job_id"])
            or (job_id is not None and data.get("job_id") != job_id)):
        raise HTTPException(503, "AI trả về lượt chụp không khớp phòng. Hãy thử lại.")
    result = {key: data.get(key) for key in PUBLIC_FIELDS}
    if data.get("state") == "completed":
        saved = data.get("result") or {}
        if saved.get("success") is not True or saved.get("valid_faces") != 5:
            raise HTTPException(503, "AI chưa xác nhận đủ 5 mẫu được lưu. Hãy kiểm tra lại kết quả.")
        result["result"] = {key: saved.get(key) for key in ("success", "valid_faces")}
    return result


def start(room_id, name, student_code):
    result = exchange("POST", "/api/faces/register-camera",
                      {"room_id": room_id, "name": name, "student_code": student_code, "samples": 5})
    return public_state(result, room_id)


def status(room_id, job_id, *, cancel=False):
    query = urllib.parse.urlencode({"room_id": room_id, "job_id": job_id})
    path = "/api/faces/camera" + ("" if cancel else "/status") + "?" + query
    return public_state(exchange("DELETE" if cancel else "GET", path), room_id, job_id)
