import json
import math
import random
import time
from datetime import datetime, timedelta, timezone
from ..config import ROOMS, MOCK_MODE, HISTORY_INTERVAL, HISTORY_RETENTION_DAYS, EVENT_RETENTION_DAYS
from ..database import connect
from .alert_service import evaluate

states = {}
tick = 0
_history_at = {}


def initialize():
    global states
    with connect() as db:
        for i, room in enumerate(ROOMS):
            # mode / last_control_source / automation come only from the ESP32's school/<room>/state (None = not reported).
            states[room["id"]] = dict(room, temperature=26.8 if i == 0 else 27.4,
                humidity=58 if i == 0 else 62, light=320 if i == 0 else 280,
                noise=-38 if i == 0 else -16, smoke=420 if i == 0 else 520, people=18,
                recognized=12, fps=15, relay1=True, relay2=i == 0, speaker=False,
                online=MOCK_MODE, camera_online=MOCK_MODE, paired=MOCK_MODE or None, updated_at=None,
                mode="manual" if MOCK_MODE else None, last_control_source="dashboard" if MOCK_MODE else None,
                automation={}, device={}, sensors={}, mq2_warming_up=False, last_seen=None, state_at=None,
                smoke_alarm=False, alarm_muted=False)
            if not MOCK_MODE:
                # Relays are unknown until the board reports them; never show a guessed OFF as real.
                states[room["id"]].update(temperature=None,humidity=None,light=None,noise=None,smoke=None,
                                          people=0,recognized=0,fps=0,relay1=None,relay2=None)
            saved = db.execute("SELECT * FROM devices WHERE room_id=?", (room["id"],)).fetchall()
            for device in saved:
                if device["type"] in ("relay1", "relay2") and MOCK_MODE:
                    states[room["id"]][device["type"]] = device["state"] == "true"
    if MOCK_MODE:
        seed_history()


def seed_history():
    with connect() as db:
        if db.execute("SELECT COUNT(*) FROM sensor_data").fetchone()[0]:
            return
        rng = random.Random(42)
        base = datetime.now(timezone.utc)
        rows = []
        # Thirty days of deterministic demonstration history, every fifteen minutes,
        # in the ESP32's units: noise in relative dBFS, smoke as raw MQ-2 ADC.
        for n in range(30 * 96, -1, -1):
            timestamp = base - timedelta(minutes=n * 15)
            wave = math.sin(timestamp.hour / 24 * math.pi * 2)
            for i, room in enumerate(ROOMS):
                rows.append((room["id"], round(26.2 + wave * 1.2 + rng.uniform(-.5,.5) + i*.4, 1),
                             round(59 + wave * 5 + rng.uniform(-3,3), 1),
                             round(320 + wave*90 + rng.uniform(-35,35)),
                             round(-40 + i*20 + rng.uniform(-5,6), 1),
                             round(rng.uniform(380,650)), timestamp.isoformat()))
        db.executemany("INSERT INTO sensor_data(room_id,temperature,humidity,light,noise,smoke,created_at) VALUES (?,?,?,?,?,?,?)", rows)
        db.execute("INSERT INTO alerts(room_id,type,value,status,created_at,resolved_at) VALUES (?,?,?,?,?,?)",
                   ("room1","high_noise",-17,"resolved",(base-timedelta(minutes=18)).isoformat(),(base-timedelta(minutes=16)).isoformat()))
        db.execute("INSERT INTO alerts(room_id,type,value,status,created_at,resolved_at) VALUES (?,?,?,?,?,?)",
                   ("room1","camera_offline",0,"resolved",(base-timedelta(minutes=47)).isoformat(),(base-timedelta(minutes=45)).isoformat()))


def list_rooms():
    with connect() as db:
        metadata = {r["id"]: dict(r) for r in db.execute("SELECT * FROM rooms")}
    return [dict(state, **metadata[room_id]) for room_id, state in states.items()]


def get_room(room_id):
    return next((r for r in list_rooms() if r["id"] == room_id), None)


def persist(room):
    room["updated_at"] = datetime.now(timezone.utc).isoformat()
    # Telemetry arrives every ~2 s; history keeps one row per room per HISTORY_INTERVAL.
    keep = time.monotonic() - _history_at.get(room["id"], float("-inf")) >= HISTORY_INTERVAL
    with connect() as db:
        if keep:
            _history_at[room["id"]] = time.monotonic()
            db.execute("INSERT INTO sensor_data(room_id,temperature,humidity,light,noise,smoke,created_at) VALUES (?,?,?,?,?,?,?)",
                       tuple(room.get(k) for k in ("id","temperature","humidity","light","noise","smoke","updated_at")))
        for key in ("relay1", "relay2", "speaker"):
            db.execute("INSERT OR REPLACE INTO devices VALUES (?,?,?,?,?)",
                       (room["id"] + "_" + key, room["id"], key, str(room[key]).lower(), room["updated_at"]))
        if keep and room.get("fps"):  # only while AI is processing; a live camera alone is not an AI count
            db.execute("INSERT INTO ai_events(room_id,people,recognized,fps,created_at) VALUES (?,?,?,?,?)",
                       (room["id"],room["people"],room["recognized"],room["fps"],room["updated_at"]))
    evaluate(room)


def record_event(room_id, kind, source=None, **data):
    """Control/device history: mode and relay changes, command results, device online/offline."""
    with connect() as db:
        db.execute("INSERT INTO events(room_id,type,source,data,created_at) VALUES (?,?,?,?,?)",
                   (room_id, kind, source, json.dumps(data, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))


def list_events(room_id, limit=20):
    with connect() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM events WHERE room_id=? ORDER BY id DESC LIMIT ?", (room_id, limit))]
    for row in rows:
        row["data"] = json.loads(row["data"])
    return rows


def cleanup():
    """Retention: sensor/AI history after HISTORY_RETENTION_DAYS, control events after EVENT_RETENTION_DAYS."""
    now = datetime.now(timezone.utc)
    history = (now - timedelta(days=HISTORY_RETENTION_DAYS)).isoformat()
    with connect() as db:
        for table in ("sensor_data", "ai_events", "face_events"):
            db.execute(f"DELETE FROM {table} WHERE created_at < ?", (history,))
        db.execute("DELETE FROM events WHERE created_at < ?", ((now - timedelta(days=EVENT_RETENTION_DAYS)).isoformat(),))


def simulate():
    global tick
    tick += 1
    for i, room in enumerate(states.values()):
        # ~10-minute cycle: real rooms drift slowly, a 2.5-minute swing read as noise on the day chart.
        wave = math.sin(tick / 48 + i)
        room.update(temperature=round(26.8 + i*.6 + wave*.7,1), humidity=round(58+i*4+wave*3),
                    light=round(320-i*40+wave*45), noise=round(-38+i*21+wave*3,1), smoke=round(420+i*80+abs(wave)*40))
        if tick % 18 == 0:
            room["people"] = max(0,min(25,room["people"] + random.choice([-1,0,1])))
            room["recognized"] = min(12,room["people"])
        persist(room)
