"""One configuration source. Real hardware remains opt-in."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOCK_MODE = os.getenv("MOCK_MODE", "true").lower() == "true"
# Relative paths resolve from the project root so the server can start from any working directory.
DATABASE_PATH = ROOT / os.getenv("DATABASE_PATH", "database/smart_school.db")
UPDATE_INTERVAL = 2
# Pi address: LAN IP, minhan.local or its Tailscale IP. MQTT_HOST is the older name for the same value.
MQTT_HOST = os.getenv("PI_HOST") or os.getenv("MQTT_HOST", "192.168.4.1")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
MQTT_TLS = os.getenv("MQTT_TLS", "false").lower() == "true"
MQTT_CLIENT_ID = os.getenv("MQTT_CLIENT_ID", "")
# AL Sever AI service base URL, e.g. http://127.0.0.1:8100. Empty keeps AI "unconfigured".
AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "").rstrip("/")
AI_LIVENESS_MIN_SCORE = float(os.getenv("AI_LIVENESS_MIN_SCORE", "0.8"))
if not 0 < AI_LIVENESS_MIN_SCORE <= 1:
    raise ValueError("AI_LIVENESS_MIN_SCORE must be between 0 (exclusive) and 1")
# One attempt per command: wait this long for the board's ACK and its confirmed state, then report, never resend.
COMMAND_TIMEOUT = float(os.getenv("COMMAND_TIMEOUT_SECONDS", "5"))
OFFLINE_TIMEOUT = 15
# Telemetry arrives every ~2 s; history keeps one row per room per interval and drops rows past retention.
HISTORY_INTERVAL = int(os.getenv("HISTORY_INTERVAL_SECONDS", "10"))
HISTORY_RETENTION_DAYS = int(os.getenv("HISTORY_RETENTION_DAYS", "30"))
EVENT_RETENTION_DAYS = int(os.getenv("EVENT_RETENTION_DAYS", "90"))
# Login guards every API and WebSocket when real devices are attached; the offline demo stays open by default.
AUTH_ENABLED = os.getenv("AUTH_ENABLED", str(not MOCK_MODE)).lower() == "true"
USERS_FILE = ROOT / os.getenv("USERS_FILE", "users.json")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
SESSION_HOURS = 12
ROOMS = [
    {"id": "room1", "name": "Phòng 1", "class_name": "Lớp A1", "floor": "Tầng 1", "capacity": 25},
    {"id": "room2", "name": "Phòng 2", "class_name": "Lớp A2", "floor": "Tầng 1", "capacity": 25},
]
DEFAULT_SETTINGS = {
    "thresholds": {
        "temperature": {"value": 32, "enabled": True},
        # The ESP32 reports uncalibrated values: INMP441 relative dBFS and MQ-2 raw 12-bit ADC.
        "noise": {"value": -20, "enabled": True},
        "light": {"value": 100, "enabled": True},
        "smoke": {"value": 1500, "enabled": True},
    },
    "rooms": ROOMS,
    "camera": {"quality": "720p", "overlay": True},
}
THRESHOLD_BOUNDS = {"temperature": (0, 60), "noise": (-100, 0), "light": (0, 2000), "smoke": (0, 4095)}
