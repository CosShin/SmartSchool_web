"""Integration boundary for the AI service (AL Sever: YOLO / ByteTrack / InsightFace on the Pi RTSP stream).

The AI service runs inference in its own process and reads RTSP itself; this backend only
polls its latest metadata, never runs inference on the FastAPI event loop.
"""
import json
import logging
import math
import time
import urllib.request
from datetime import datetime, timezone
from .. import config
from ..database import connect
from .room_service import states
from . import safety_service

FACE_EVENT_SECONDS = 60  # one "recently recognized" row per person per room per minute
status = "offline" if config.AI_SERVICE_URL else "unconfigured"
_frames = {}
_faces = {}
LIVENESS_MODEL = "insightface-rgb:87a9ac1dbb16"
LIVENESS_MAX_AGE = 1.0


def finite(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def verified_face(person, now):
    """Do not trust recognized_count or a cached name from an older AI server."""
    face = person.get("face") or {}
    pad = face.get("liveness") or {}
    score, threshold, captured = pad.get("score"), pad.get("threshold"), face.get("matched_at")
    return (person.get("observed") is True and face.get("detected") is True
            and face.get("status") == "known" and face.get("identity_state") == "confirmed"
            and bool(face.get("name")) and pad.get("status") == "live"
            and pad.get("model") == LIVENESS_MODEL and finite(score) and finite(threshold)
            and config.AI_LIVENESS_MIN_SCORE <= threshold <= score <= 1
            and finite(captured) and 0 <= now - captured < LIVENESS_MAX_AGE)


def pad_ready(result):
    pad = result.get("liveness") or {}
    return (result.get("camera", {}).get("online") is True
            and result.get("ai", {}).get("yolo") == "running"
            and result.get("ai", {}).get("face_recognition") == "running"
            and pad.get("enabled") is True and pad.get("status") == "running"
            and pad.get("model") == LIVENESS_MODEL)


def record_faces(room_id, faces):
    with connect() as db:
        db.executemany("INSERT INTO face_events(room_id,name,confidence,created_at) VALUES (?,?,?,?)",
                       [(room_id, f["name"], f["confidence"], datetime.now(timezone.utc).isoformat()) for f in faces])


def update_counts(room_id, people, recognized, fps):
    if room_id not in states or not 0 <= recognized <= people or fps < 0:
        raise ValueError("Invalid AI event")
    states[room_id].update(people=people, recognized=recognized, fps=fps)


def overlay(result):
    """Boxes and names only: student codes, person IDs and performance data stay server-side."""
    people = []
    now = time.time()
    for person in result.get("people", []):
        face = person.get("face") or {}
        verified = pad_ready(result) and verified_face(person, now)
        state = "known" if verified else face.get("status")
        if not verified and state == "known":
            state = "liveness_rejected"
        people.append({"track_id": person.get("track_id"), "bbox": person.get("bbox"),
                       "observed": person.get("observed"),
                       "face": {"status": state, "name": face.get("name") if verified else None}})
    return {"room_id": result.get("room_id"), "frame_size": result.get("frame_size"),
            "people": people, "safety": safety_service.public_state(result)}


def fetch():
    """Blocking GET of the latest AI metadata; call it off the event loop."""
    with urllib.request.urlopen(config.AI_SERVICE_URL + "/api/ai/results", timeout=1.5) as response:
        return json.load(response)


def apply(result):
    """Copy one AI result into room state. None (unreachable) or a stalled pipeline zeroes the counts."""
    global status
    for room in states.values():
        room.update(people=0, recognized=0, fps=0,
                    safety=safety_service.unavailable(),
                    liveness={"status": "offline", "spoof_count": 0, "inconclusive_count": 0})
    if isinstance(result, dict) and result.get("room_id") in states:
        visual = safety_service.public_state(result)
        states[result["room_id"]]["safety"] = visual
        try:
            safety_service.record(result["room_id"], visual)
        except Exception:
            logging.exception("Camera alert persistence failed; other AI updates continue")
    age = result.get("metadata_age_seconds") if isinstance(result, dict) else None
    fresh = (isinstance(result, dict) and result.get("camera", {}).get("online") is True
             and result.get("ai", {}).get("yolo") == "running" and finite(age) and 0 <= age < 5)
    status = "online" if fresh else "offline"
    room_id = result.get("room_id") if fresh else None
    if room_id not in states:
        return
    now = time.monotonic()
    processed = result["performance"]["processed_frames"]
    previous = _frames.get(room_id)
    _frames[room_id] = (processed, now)
    fps = round(max(0, processed - previous[0]) / (now - previous[1]), 1) if previous and now > previous[1] else 0
    known = [p["face"] for p in result.get("people", [])
             if pad_ready(result) and verified_face(p, time.time())]
    update_counts(room_id, result["people_count"], len(known), fps)
    pad = result.get("liveness") or {}
    states[room_id]["liveness"] = {
        "status": "running" if pad_ready(result) else (
            "error" if pad.get("status") == "error" else "unavailable"),
        "spoof_count": sum((p.get("face") or {}).get("status") == "spoof"
                           for p in result.get("people", [])),
        "inconclusive_count": sum((p.get("face") or {}).get("status") == "liveness_rejected"
                                  for p in result.get("people", [])),
    }
    # Only fresh strong gallery matches: a "held" or "tracking" name carries a weak or anchor score.
    new = [f for f in known if now - _faces.get((room_id, f["name"]), float("-inf")) > FACE_EVENT_SECONDS]
    for face in new:
        _faces[(room_id, face["name"])] = now
    if new:
        record_faces(room_id, [{"name": f["name"], "confidence": f.get("identity_similarity") or f.get("similarity") or 0}
                               for f in new])
