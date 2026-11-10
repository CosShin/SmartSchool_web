"""FastAPI application plus phased webcam and full recognition debug runners."""

import argparse
import json
import logging
import time
from pathlib import Path

import cv2
import numpy as np

from ai.config import Settings
from ai.core.ai_pipeline import CameraWorker, Stage
from ai.utils.image_utils import draw_debug
from ai.utils.logger import configure_logging

log = logging.getLogger(__name__)


def main(default_stage: Stage = "counting") -> int:
    parser = argparse.ArgumentParser(description="Smart Classroom — Phase 1–4 local demo")
    parser.add_argument("--stage", choices=["camera", "detection", "tracking", "counting"],
                        default=default_stage)
    parser.add_argument("--duration", type=float, default=0, help="Seconds; 0 runs until Q/Ctrl+C")
    parser.add_argument("--no-debug", action="store_true", help="Do not open an OpenCV window")
    parser.add_argument("--debug", action="store_true", help="Force the OpenCV debug window on")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--webcam-id", type=int)
    parser.add_argument("--report", type=Path, help="Write a metadata-only diagnostic JSON on exit")
    parser.add_argument("--with-faces", action="store_true", help="Enable phases 5–7 in this demo")
    parser.add_argument("--serve", action="store_true", help="Run the complete FastAPI AI service")
    args = parser.parse_args()
    if args.duration < 0:
        parser.error("--duration must be nonnegative")
    overrides = {}
    if args.device:
        overrides["device"] = args.device
    if args.webcam_id is not None:
        overrides["webcam_id"] = args.webcam_id
    if args.no_debug:
        overrides["debug_view"] = False
    elif args.debug:
        overrides["debug_view"] = True
    settings = Settings(**overrides)
    configure_logging(settings.log_level)
    if args.serve:
        if settings.debug_view:
            from ai.core.api_debug import serve_with_debug

            return serve_with_debug(settings, args.duration)
        import uvicorn

        from ai.api.app import create_app

        uvicorn.run(create_app(settings), host=settings.ai_host, port=settings.ai_port)
        return 0
    runtime = None
    if args.with_faces:
        if args.stage != "counting":
            parser.error("--with-faces requires --stage counting")
        from ai.core.service import ServiceRuntime

        runtime = ServiceRuntime(settings)
        worker = runtime.worker
    else:
        worker = CameraWorker(settings, args.stage)
    report = {
        "stage": args.stage, "camera_frames_seen": 0, "max_people_count": 0,
        "max_person_detections": 0,
        "max_recognized_count": 0, "max_unknown_count": 0,
        "unique_track_ids": [], "finished_cleanly": False,
    }
    track_ids: set[int] = set()
    started = time.monotonic()
    last_log = 0.0
    last_frame = -1
    display_started = False
    try:
        if runtime:
            runtime.start()
        else:
            worker.start()
        # Duration measures the camera session, excluding initial model load/download.
        started = time.monotonic()
        while not args.duration or time.monotonic() - started < args.duration:
            result = worker.results.latest()
            packet = worker.stream.buffer.latest(last_frame)
            report["max_people_count"] = max(
                report["max_people_count"], result.get("people_count", 0)
            )
            report["max_person_detections"] = max(
                report["max_person_detections"], len(result.get("detections", []))
            )
            for key in ("recognized_count", "unknown_count"):
                report[f"max_{key}"] = max(report[f"max_{key}"], result.get(key, 0))
            track_ids.update(p["track_id"] for p in result.get("people", []))
            if packet:
                last_frame = packet.sequence
                report["camera_frames_seen"] += 1
                report["last_frame_intensity"] = {
                    "min": int(packet.frame.min()), "max": int(packet.frame.max()),
                    "mean": round(float(packet.frame.mean()), 2),
                }
            if settings.debug_view:
                if packet:
                    canvas = draw_debug(packet.frame, result)
                elif not worker.stream.status()["online"]:
                    canvas = np.zeros((360, 640, 3), dtype=np.uint8)
                    cv2.putText(canvas, "Camera offline - reconnecting | Q: quit", (20, 170),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 190, 255), 2)
                else:
                    canvas = None
                if canvas is not None:
                    cv2.imshow("Smart Classroom AI", canvas)
                    display_started = True
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
                if display_started and cv2.getWindowProperty(
                    "Smart Classroom AI", cv2.WND_PROP_VISIBLE
                ) < 1:
                    break
            now = time.monotonic()
            if now - last_log >= 2:
                log.info("Camera=%s FPS=%.1f People=%s AI=%s Device=%s",
                         result.get("camera", {}).get("online", False),
                         result.get("camera", {}).get("fps", 0),
                         result.get("people_count", 0),
                         result.get("ai", {}).get("yolo", "starting"),
                         result.get("performance", {}).get("device", "none"))
                last_log = now
            time.sleep(0.01)
        report["finished_cleanly"] = True
    except KeyboardInterrupt:
        report["finished_cleanly"] = True
        log.info("Stopping by keyboard interrupt")
    except Exception:
        log.exception("Demo failed")
    finally:
        final_result = worker.results.latest()
        if runtime:
            runtime.stop()
        else:
            worker.stop()
        if settings.debug_view:
            cv2.destroyAllWindows()
        report.update({
            "duration_seconds": round(time.monotonic() - started, 2),
            "unique_track_ids": sorted(track_ids),
            "last_result": final_result,
            "pipeline_errors": worker.pipeline.errors,
        })
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            log.info("Diagnostic report: %s", args.report)
    if not report["finished_cleanly"] or not report["camera_frames_seen"]:
        return 1
    if args.stage != "camera" and (worker.pipeline.errors or not worker.pipeline.processed_frames):
        return 2
    if args.with_faces and settings.enable_face_recognition and (
        worker.pipeline.face_status == "error" or worker.pipeline.face_errors
    ):
        return 3
    return 0


from ai.api.app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    raise SystemExit(main())
