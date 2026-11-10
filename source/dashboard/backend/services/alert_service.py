from datetime import datetime, timezone
from ..database import connect, get_settings

TYPES = {"temperature": "high_temperature", "noise": "high_noise", "light": "low_light", "smoke": "smoke"}


def now():
    return datetime.now(timezone.utc).isoformat()


def evaluate(room):
    thresholds = get_settings()["thresholds"]
    with connect() as db:
        for sensor, rule in thresholds.items():
            value = room.get(sensor)
            if value is None or not rule["enabled"]:
                continue
            breached = value < rule["value"] if sensor == "light" else value > rule["value"]
            # One event per type per room in a five minute window avoids alarm storms.
            recent = db.execute("SELECT id FROM alerts WHERE room_id=? AND type=? AND (status='unresolved' OR julianday(?) - julianday(created_at)<5.0/1440)",
                                (room["id"], TYPES[sensor], now())).fetchone()
            if breached and not recent:
                db.execute("INSERT INTO alerts(room_id,type,value,created_at) VALUES (?,?,?,?)",
                           (room["id"], TYPES[sensor], value, now()))


def list_alerts():
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM alerts ORDER BY created_at DESC LIMIT 1000")]


def resolve(alert_id):
    with connect() as db:
        result = db.execute("UPDATE alerts SET status='resolved',resolved_at=? WHERE id=?", (now(), alert_id))
        return bool(result.rowcount)
