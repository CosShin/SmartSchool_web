"""Short-lived SQLite connections are safe across HTTP and MQTT threads."""
import json
import sqlite3
from .config import DATABASE_PATH, ROOMS, DEFAULT_SETTINGS


def connect():
    db = sqlite3.connect(str(DATABASE_PATH), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS rooms (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, class_name TEXT NOT NULL,
          floor TEXT NOT NULL, capacity INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sensor_data (
          id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT NOT NULL REFERENCES rooms(id),
          temperature REAL, humidity REAL, light REAL, noise REAL, smoke REAL, created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS sensor_room_time ON sensor_data(room_id, created_at);
        CREATE TABLE IF NOT EXISTS alerts (
          id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT REFERENCES rooms(id),
          type TEXT NOT NULL, value REAL, status TEXT NOT NULL DEFAULT 'unresolved',
          created_at TEXT NOT NULL, resolved_at TEXT);
        CREATE TABLE IF NOT EXISTS devices (
          id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id), type TEXT NOT NULL,
          state TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ai_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT REFERENCES rooms(id),
          people INTEGER, recognized INTEGER, fps REAL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS face_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT REFERENCES rooms(id),
          name TEXT, confidence REAL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT REFERENCES rooms(id), type TEXT NOT NULL,
          source TEXT, data TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS events_room_time ON events(room_id, created_at);
        CREATE INDEX IF NOT EXISTS ai_room_time ON ai_events(room_id, created_at);
        CREATE TABLE IF NOT EXISTS camera_alert_receipts (
          event_id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id), created_at TEXT NOT NULL);
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(alerts)")}
        for name, definition in (("source", "TEXT NOT NULL DEFAULT 'sensor'"), ("details", "TEXT NOT NULL DEFAULT '{}'")):
            if name not in columns:
                db.execute(f"ALTER TABLE alerts ADD COLUMN {name} {definition}")
        db.executemany("INSERT OR IGNORE INTO rooms VALUES (:id,:name,:class_name,:floor,:capacity)", ROOMS)
        db.execute("INSERT OR IGNORE INTO settings VALUES (1,?)", (json.dumps(DEFAULT_SETTINGS),))
        # Noise moved from dB to relative dBFS (always <= 0) and smoke from ppm to raw ADC (clean air ~400):
        # a stored noise > 0 or smoke < 100 is from the old units and would alarm forever or never.
        settings = json.loads(db.execute("SELECT data FROM settings WHERE id=1").fetchone()["data"])
        thresholds = settings["thresholds"]
        stale = [key for key, old in (("noise", thresholds["noise"]["value"] > 0), ("smoke", thresholds["smoke"]["value"] < 100)) if old]
        for key in stale:
            thresholds[key] = DEFAULT_SETTINGS["thresholds"][key]
        if stale:
            db.execute("UPDATE settings SET data=? WHERE id=1", (json.dumps(settings, ensure_ascii=False),))


def get_settings():
    with connect() as db:
        return json.loads(db.execute("SELECT data FROM settings WHERE id=1").fetchone()["data"])


def save_settings(data):
    with connect() as db:
        db.execute("UPDATE settings SET data=? WHERE id=1", (json.dumps(data, ensure_ascii=False),))
        for room in data["rooms"]:
            db.execute("UPDATE rooms SET name=?,class_name=?,capacity=? WHERE id=?",
                       (room["name"], room["class_name"], room["capacity"], room["id"]))
