"""Run the API and its OpenCV preview against one shared camera/model runtime."""

import logging
import threading
import time

import cv2
import numpy as np
import uvicorn

from ai.api.app import create_app
from ai.config import Settings
from ai.core.service import ServiceRuntime
from ai.recognition.webcam_registration import ACTIVE
from ai.utils.image_utils import draw_debug

log = logging.getLogger(__name__)
WINDOW = "Smart Classroom AI"


def serve_with_debug(settings: Settings, duration: float = 0) -> int:
    runtime = ServiceRuntime(settings)
    server = uvicorn.Server(uvicorn.Config(
        create_app(settings, runtime), host=settings.ai_host, port=settings.ai_port,
        timeout_graceful_shutdown=5,
    ))
    thread = threading.Thread(target=server.run, name="api-server", daemon=True)
    sequence = -1
    started = None
    notice = None
    notice_until = 0.0
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 960, 540)
    thread.start()
    try:
        while thread.is_alive():
            if server.started and started is None:
                started = time.monotonic()
            if duration and started and time.monotonic() - started >= duration:
                break
            packet = runtime.worker.stream.buffer.latest(sequence)
            enrollment = runtime.webcam_registration
            enrollment_status = enrollment.status() if enrollment else None
            if notice and time.monotonic() < notice_until:
                enrollment_status = {"state": "failed", "captured": 0, "target_samples": 5,
                                     "message": notice}
            if packet:
                sequence = packet.sequence
                result = runtime.results()
                cv2.imshow(WINDOW, draw_debug(packet.frame, result, enrollment_status))
            elif not runtime.worker.stream.status()["online"]:
                canvas = np.zeros((405, 720, 3), np.uint8)
                label = ("Loading YOLO + InsightFace..." if not server.started
                         else "Camera offline - reconnecting...")
                cv2.putText(canvas, label, (25, 180), cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (0, 210, 255), 2)
                cv2.putText(canvas, "Q: quit", (25, 220), cv2.FONT_HERSHEY_SIMPLEX,
                            0.65, (230, 230, 230), 1)
                cv2.imshow(WINDOW, canvas)
            key = cv2.waitKey(15) & 0xFF
            if key == ord("q"):
                break
            if key == 27 and enrollment:
                enrollment.cancel()
            if key == ord("r") and enrollment and enrollment.status()["state"] not in ACTIVE:
                try:
                    from ai.utils.enrollment_dialog import ask_enrollment

                    request = ask_enrollment(enrollment.status())
                    if request:
                        enrollment.start(request)
                    notice = None
                except Exception as exc:
                    notice, notice_until = str(exc), time.monotonic() + 10
                    log.warning("Cannot start webcam enrollment: %s", exc)
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    except KeyboardInterrupt:
        log.info("Stopping camera and API")
    finally:
        server.should_exit = True
        cv2.destroyAllWindows()
        thread.join(timeout=25)
        if thread.is_alive():
            log.error("API shutdown did not finish within 25 seconds")
    return 0 if server.started and not thread.is_alive() else 1
