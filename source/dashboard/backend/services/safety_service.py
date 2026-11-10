"""Validate fresh, actor-free camera evidence and persist deduplicated alerts."""
import json
import math
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from fastapi import HTTPException

from .. import config
from ..database import connect
from ..safety_models import SafetySettings

MODEL = "fire-smoke-onnx:06f04aa1b88d"
KINDS = {"fire": "camera_fire", "smoke": "camera_smoke", "crowding": "crowding"}


def finite(value):
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def fresh(value, now, age=3):
    return finite(value) and 0 <= now-value < age


def bbox(value):
    if not isinstance(value, dict) or not all(finite(value.get(k)) for k in ("x", "y", "w", "h")):
        return None
    result = {k: value[k] for k in ("x", "y", "w", "h")}
    if (not 0 <= result["x"] < 1 or not 0 <= result["y"] < 1 or not 0 < result["w"] <= 1
            or not 0 < result["h"] <= 1 or result["x"]+result["w"] > 1.00001
            or result["y"]+result["h"] > 1.00001):
        return None
    return result


def unavailable():
    return {"version": 1, "fire": {"status": "offline", "detections": []},
            "crowd": {"status": "offline", "groups": []}, "events": []}


def objects(value):
    return [item for item in value[:40] if isinstance(item, dict)] if isinstance(value, list) else []


def public_state(result, now=None):
    now = time.time() if now is None else now
    public = unavailable()
    if not isinstance(result, dict):
        return public
    data, age = result.get("safety"), result.get("metadata_age_seconds")
    if (not isinstance(data, dict) or data.get("version") != 1
            or data.get("room_id") != result.get("room_id")
            or not isinstance(result.get("camera"), dict) or result["camera"].get("online") is not True
            or not finite(age) or not 0 <= age < 3
            or not fresh(result.get("frame_timestamp"), now)):
        return public
    try:
        policy = SafetySettings.model_validate(data["settings"])
    except (ValueError, KeyError, TypeError):
        return public
    public["settings"] = policy.model_dump()
    public["region"] = policy.region.model_dump()
    for branch, enabled in (("fire", policy.fire_enabled), ("crowd", policy.crowd_enabled)):
        source = data.get(branch) if isinstance(data.get(branch), dict) else {}
        status = source.get("status")
        ready = (enabled and status == "running" and fresh(source.get("sampled_at"), now)
                 and (branch != "fire" or source.get("model") == MODEL))
        public[branch]["status"] = "disabled" if not enabled else "running" if ready else "error" if status == "error" else "starting"
        if ready and branch == "fire":
            for item in objects(source.get("detections")):
                box, score, kind = bbox(item.get("bbox")), item.get("confidence"), item.get("kind")
                if box and kind in {"fire", "smoke"} and finite(score) and 0 <= score <= 1:
                    public[branch]["detections"].append({"bbox": box, "confidence": score, "kind": kind})
        if ready and branch == "crowd":
            for item in objects(source.get("groups")):
                box, count, seconds = bbox(item.get("bbox")), item.get("count"), item.get("seconds")
                if box and type(count) is int and 2 <= count <= 100 and finite(seconds) and 0 <= seconds <= 86400:
                    public[branch]["groups"].append({"bbox": box, "count": count, "seconds": seconds, "active": item.get("active") is True})
    for item in objects(data.get("events")):
        if not isinstance(item, dict):
            continue
        kind, event_id = item.get("kind"), item.get("id")
        branch = "crowd" if kind == "crowding" else "fire"
        box, started, observed = bbox(item.get("bbox")), item.get("started_at"), item.get("observed_at")
        if (kind not in KINDS or not isinstance(event_id, str) or not re.fullmatch(r"[0-9a-f]{32}", event_id)
                or public[branch]["status"] != "running" or not box or not fresh(observed, now)
                or not finite(started) or not 0 <= observed-started <= 86400):
            continue
        evidence = {"id": event_id, "kind": kind, "bbox": box, "started_at": started, "observed_at": observed}
        if kind == "crowding":
            count = item.get("count")
            if type(count) is not int or not policy.crowd_min_people <= count <= 100 or observed-started+0.01 < policy.crowd_seconds:
                continue
            evidence.update(count=count, seconds=round(observed-started, 1))
        else:
            score = item.get("confidence")
            threshold = policy.fire_confidence if kind == "fire" else policy.smoke_confidence
            if not finite(score) or not threshold <= score <= 1 or observed-started+0.01 < policy.fire_confirm_seconds:
                continue
            evidence.update(confidence=score, model=MODEL)
        public["events"].append(evidence)
    return public


def record(room_id, state):
    if not state["events"]:
        return
    created = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        for event in state["events"]:
            inserted = db.execute("INSERT OR IGNORE INTO camera_alert_receipts(event_id,room_id,created_at) VALUES(?,?,?)",
                                  (event["id"], room_id, created)).rowcount
            if not inserted:
                continue
            kind = KINDS[event["kind"]]
            recent = db.execute("SELECT id FROM alerts WHERE room_id=? AND type=? AND (status='unresolved' OR julianday(?)-julianday(created_at)<5.0/1440)", (room_id, kind, created)).fetchone()
            if recent:
                continue
            value = event["count"] if kind == "crowding" else round(event["confidence"]*100, 1)
            detail = dict(event, region=state["region"])
            db.execute("INSERT INTO alerts(room_id,type,value,created_at,source,details) VALUES(?,?,?,?,?,?)",
                       (room_id, kind, value, created, "camera_ai", json.dumps(detail, allow_nan=False)))
        db.execute("DELETE FROM camera_alert_receipts WHERE julianday(created_at)<julianday('now','-7 days')")


def exchange(room_id, policy=None):
    if not config.AI_SERVICE_URL:
        raise HTTPException(503, "Dịch vụ AI chưa được cấu hình.")
    body = policy.model_dump_json().encode() if policy is not None else None
    request = urllib.request.Request(config.AI_SERVICE_URL+"/api/safety/"+room_id, data=body,
                                     method="PUT" if body else "GET", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.loads(response.read(65537))
        if data.get("room_id") != room_id:
            raise ValueError("Wrong room")
        return {"room_id": room_id, "settings": SafetySettings.model_validate(data["settings"]).model_dump()}
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            raise HTTPException(409, "Phòng này chưa có camera AI được cấu hình.") from exc
        raise HTTPException(503, "Chưa cập nhật được cấu hình AI.") from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(503, "AI chưa sẵn sàng. Hãy thử lại.") from exc
