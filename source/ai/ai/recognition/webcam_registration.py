"""Bounded enrollment from the existing capture buffer; never open a second webcam."""

import copy
import hashlib
import logging
import threading
import time
from uuid import uuid4

import cv2
import numpy as np

from ai.database.models import WebcamRegistrationRequest
from ai.recognition.face_registration import CapturedFace, DuplicateEnrollment
from ai.recognition.liveness import passed

log = logging.getLogger(__name__)
ACTIVE = {"countdown", "capturing", "saving", "cancelling"}


class EnrollmentConflict(RuntimeError):
    pass


class EnrollmentNotFound(ValueError):
    pass


class WebcamRegistration:
    def __init__(self, settings, stream, registration) -> None:
        self.settings, self.stream, self.registration = settings, stream, registration
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._closed = False
        self._state = {
            "state": "idle",
            "captured": 0,
            "target_samples": 5,
            "message": "Nhan R de dang ky khuon mat",
            "result": None,
        }

    def _check_job(self, job_id):
        if job_id is not None and job_id != self._state.get("job_id"):
            raise EnrollmentNotFound("Không tìm thấy lượt chụp này.")

    def status(self, job_id=None) -> dict:
        with self._lock:
            self._check_job(job_id)
            return copy.deepcopy(self._state)

    def _update(self, **values) -> None:
        with self._lock:
            self._state.update(values)

    def _check_target(self, request) -> None:
        if request.replace_existing:
            return
        with self.registration.database.connect() as conn:
            row = conn.execute(
                "SELECT id FROM persons WHERE student_code=? LIMIT 1",
                (request.student_code,),
            ).fetchone()
        if row:
            raise EnrollmentConflict("Mã này đã tồn tại. Hãy dùng mã mới.")

    def start(self, request: WebcamRegistrationRequest, *, allow_rtsp=False, room_id=None) -> dict:
        if room_id is not None and room_id != self.settings.room_id:
            raise EnrollmentConflict("Phòng này chưa có camera AI được cấu hình.")
        if self.settings.camera_mode != "webcam" and not allow_rtsp:
            raise EnrollmentConflict("Đăng ký RTSP cần dùng chức năng camera trên Dashboard.")
        if not self.registration.detector or not self.settings.enable_face_recognition:
            raise EnrollmentConflict("Nhận diện và kiểm tra người thật chưa sẵn sàng.")
        if not self.stream.status()["online"]:
            raise EnrollmentConflict("Camera đang offline. Hãy chờ kết nối lại.")
        with self._lock:
            if self._closed or self._state["state"] in ACTIVE:
                raise EnrollmentConflict("Đang có một lượt chụp khác. Hãy chờ hoàn tất.")
            with self.registration.lock:
                self._check_target(request)
            self._stop.clear()
            self._state = {
                "job_id": uuid4().hex,
                "room_id": self.settings.room_id,
                "state": "countdown",
                "name": request.name,
                "student_code": request.student_code,
                "captured": 0,
                "target_samples": request.samples,
                "result": None,
                "hint": "preparing",
                "liveness": "pending",
                "countdown_until": time.time() + self.settings.webcam_registration_countdown,
                "expires_at": (
                    time.time()
                    + self.settings.webcam_registration_countdown
                    + self.settings.webcam_registration_timeout
                ),
                "message": "Chuẩn bị: chỉ một người trước camera, nhìn thẳng.",
            }
            self._thread = threading.Thread(
                target=self._run, args=(request,), name="webcam-enrollment", daemon=True
            )
            self._thread.start()
            return copy.deepcopy(self._state)

    def cancel(self, job_id=None) -> bool:
        with self._lock:
            self._check_job(job_id)
            if self._state["state"] not in ACTIVE or self._state["state"] == "saving":
                return False
            self._stop.set()
            self._state.update(state="cancelling", hint="cancelling", message="Đang hủy lượt chụp…")
        return True

    def stop(self) -> None:
        self._closed = True
        self.cancel()
        if self._thread:
            self._thread.join(timeout=7)

    def _run(self, request) -> None:
        photos, hashes, reference = [], set(), None
        latest = self.stream.buffer.latest()
        sequence = latest.sequence if latest else -1
        session, next_sample = latest.session if latest else None, 0.0
        started = time.monotonic()
        try:
            if self._stop.wait(self.settings.webcam_registration_countdown):
                return
            self._update(
                state="capturing",
                hint="look_straight",
                message="Nhìn thẳng, sau đó nghiêng đầu nhẹ sang hai bên.",
            )
            deadline = time.monotonic() + self.settings.webcam_registration_timeout
            while len(photos) < request.samples and not self._stop.is_set():
                now = time.monotonic()
                if now >= deadline:
                    raise EnrollmentConflict(
                        "Hết thời gian: chưa đủ mẫu đạt yêu cầu, chưa lưu dữ liệu."
                    )
                if not self.stream.status()["online"]:
                    raise EnrollmentConflict("Camera mất kết nối. Chưa lưu dữ liệu.")
                if now < next_sample:
                    self._stop.wait(min(0.1, next_sample - now))
                    continue
                packet = self.stream.buffer.latest(sequence)
                if (
                    not packet
                    or packet.captured_at < started
                    or not 0 <= now - packet.captured_at < self.settings.camera_stale_seconds
                ):
                    self._stop.wait(0.05)
                    continue
                sequence = packet.sequence
                if session is None:
                    session = packet.session
                elif session != packet.session:
                    raise EnrollmentConflict("Camera đã kết nối lại. Hãy bắt đầu lượt chụp mới.")
                faces = self.registration.detector.detect(packet.frame)
                if (
                    not 0
                    <= time.monotonic() - packet.captured_at
                    < self.settings.camera_stale_seconds
                ):
                    self._update(
                        hint="stale_frame",
                        liveness="pending",
                        message="Khung hình bị trễ. Đang chờ hình mới từ camera.",
                    )
                    continue
                if len(faces) != 1:
                    self._update(
                        hint="no_face" if not faces else "multiple_faces",
                        liveness="pending",
                        message=(
                            "Chưa thấy mặt: nhìn thẳng và tiến gần camera."
                            if not faces
                            else "Chỉ một người được đứng trước camera."
                        ),
                    )
                    self._stop.wait(0.1)
                    continue
                face = faces[0]
                if not passed(face.liveness) or face.embedding is None:
                    spoof = (face.liveness or {}).get("status") == "spoof"
                    self._update(
                        hint="spoof" if spoof else "inconclusive",
                        liveness="spoof" if spoof else "inconclusive",
                        message=(
                            "Nghi ảnh giả: bỏ ảnh hoặc màn hình khỏi camera."
                            if spoof
                            else "Chưa xác minh người thật: giữ mặt rõ, đủ sáng."
                        ),
                    )
                    self._stop.wait(0.1)
                    continue
                x1, y1, x2, y2 = face.bbox
                if min(x2 - x1, y2 - y1) < self.settings.webcam_registration_min_face_size:
                    self._update(
                        hint="face_too_small",
                        liveness="live",
                        message="Khuôn mặt còn nhỏ. Hãy tiến gần camera hơn.",
                    )
                    self._stop.wait(0.1)
                    continue
                if reference is not None and float(reference @ face.embedding) < (
                    self.settings.webcam_registration_consistency
                ):
                    raise EnrollmentConflict("Khuôn mặt thay đổi giữa lượt chụp. Chưa lưu dữ liệu.")
                height, width = packet.frame.shape[:2]
                pad = max(x2 - x1, y2 - y1) * 0.4
                crop = packet.frame[
                    max(0, int(y1 - pad)) : min(height, int(y2 + pad)),
                    max(0, int(x1 - pad)) : min(width, int(x2 + pad)),
                ]
                if not crop.size:
                    continue
                ok, encoded = cv2.imencode(".jpg", crop)
                if not ok:
                    raise OSError("Khong ma hoa duoc anh dang ky")
                contents = encoded.tobytes()
                digest = hashlib.sha256(contents).digest()
                if digest in hashes:
                    self._update(
                        hint="move_slightly",
                        liveness="live",
                        message="Nghiêng đầu nhẹ để lấy thêm mẫu khác.",
                    )
                    self._stop.wait(0.1)
                    continue
                hashes.add(digest)
                photos.append(
                    CapturedFace(
                        np.asarray(face.embedding).copy(),
                        contents,
                        copy.deepcopy(face.liveness),
                        sequence,
                        session,
                    )
                )
                if reference is None:
                    reference = np.asarray(face.embedding).copy()
                next_sample = time.monotonic() + self.settings.webcam_registration_interval
                self._update(
                    captured=len(photos),
                    liveness="live",
                    hint="sample_accepted",
                    message="Mẫu đạt kiểm tra người thật. Nghiêng đầu nhẹ để tiếp tục.",
                )
            if self._stop.is_set():
                return
            latest = self.stream.buffer.latest()
            if (
                not self.stream.status()["online"]
                or latest is None
                or latest.session != session
                or not 0
                <= time.monotonic() - latest.captured_at
                < self.settings.camera_stale_seconds
            ):
                raise EnrollmentConflict("Camera mất kết nối hoặc đổi phiên. Chưa lưu dữ liệu.")
            with self._lock:
                if self._stop.is_set():
                    return
                self._state.update(state="saving", hint="saving", message="Đang lưu khuôn mặt…")
            with self.registration.lock:
                self._check_target(request)  # avoid replacing a profile created during capture
                result = self.registration.register_captured(
                    request.name,
                    request.student_code,
                    photos,
                    replace_existing=request.replace_existing,
                )
            self._update(
                state="completed",
                hint="completed",
                result=result,
                message="Đã thêm khuôn mặt. Camera có thể nhận diện người này ngay.",
            )
            log.info("Camera enrollment completed (%s samples)", len(photos))
        except Exception as exc:
            log.warning("Camera enrollment failed: %s", type(exc).__name__)
            message = (
                str(exc)
                if isinstance(exc, (EnrollmentConflict, DuplicateEnrollment))
                else "Không hoàn tất đăng ký. Chưa xác nhận lưu; hãy thử lại."
            )
            self._update(state="failed", hint="failed", message=message, result=None)
        finally:
            photos.clear()
            if self._stop.is_set() and self.status()["state"] != "completed":
                self._update(
                    state="cancelled",
                    hint="cancelled",
                    message="Đã hủy, không lưu mẫu.",
                    result=None,
                )
