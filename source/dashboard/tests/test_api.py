"""Integration checks against a disposable database, never the demo database."""
import json
import os
import tempfile
from pathlib import Path

TEST_DIR = tempfile.TemporaryDirectory(prefix="ttl-classroom-tests-")
os.environ["DATABASE_PATH"] = str(Path(TEST_DIR.name) / "test.db")
os.environ["MOCK_MODE"] = "true"

import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.database import connect


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as session:
        yield session


def test_room_data_and_schema(client):
    rooms = client.get("/api/rooms").json()
    assert [r["id"] for r in rooms] == ["room1", "room2"]
    assert all(r["online"] and 0 <= r["people"] <= 25 for r in rooms)
    assert client.get("/api/rooms/missing").status_code == 404
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"rooms", "sensor_data", "alerts", "devices", "ai_events", "face_events"} <= names


def test_control_ack_and_persistence(client):
    response = client.post("/api/rooms/room1/control",json={"relay1":False})
    assert response.status_code == 200
    assert response.json()["room"]["relay1"] is False
    assert client.get("/api/rooms/room1").json()["relay1"] is False
    with connect() as db:
        assert db.execute("SELECT state FROM devices WHERE id='room1_relay1'").fetchone()[0] == "false"
    assert client.post("/api/rooms/room1/control",json={}).status_code == 422
    assert client.post("/api/rooms/room1/speaker",json={"speaker":"unknown"}).status_code == 422
    assert client.post("/api/rooms/room1/speaker",json={"speaker":"warning"}).json()["success"]


def test_history_filters_pagination_and_csv(client):
    root = "/api/rooms/room1/history"
    hour = client.get(root, params={"range":"1h"}).json()
    month = client.get(root, params={"range":"30d", "limit":10}).json()
    assert month["total"] > hour["total"] > 0
    assert len(month["chart"]) <= 120
    assert month["summary"]["temperature"]["min"] <= month["summary"]["temperature"]["avg"] <= month["summary"]["temperature"]["max"]
    second = client.get(root,params={"range":"30d","page":2,"limit":10}).json()
    assert second["records"][0]["id"] != month["records"][0]["id"]
    assert all(r["room_id"] == "room1" for r in month["records"])
    csv = client.get(root,params={"range":"1h","sensor":"noise","export":True})
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.lstrip("\ufeff").splitlines()[0] == "created_at,room_id,noise"
    assert client.get(root,params={"date":"invalid"}).status_code == 422
    assert client.get(root,params={"page":0}).status_code == 422
    assert client.get(root,params={"date":"2000-01-01"}).json()["total"] == 0


def test_alert_resolve_and_settings_validation(client):
    alert = client.get("/api/alerts").json()[0]
    assert client.post("/api/alerts/{}/resolve".format(alert["id"])).json()["success"]
    updated = next(a for a in client.get("/api/alerts").json() if a["id"]==alert["id"])
    assert updated["status"] == "resolved" and updated["resolved_at"]
    assert client.post("/api/alerts/999999/resolve").status_code == 404
    settings = client.get("/api/settings").json()
    settings["thresholds"]["noise"]["value"] = -15
    settings["thresholds"]["smoke"]["enabled"] = False
    assert client.put("/api/settings",json=settings).status_code == 200
    assert client.get("/api/settings").json()["thresholds"]["noise"]["value"] == -15
    settings["thresholds"]["noise"]["value"] = 5  # relative dBFS never exceeds 0
    assert client.put("/api/settings",json=settings).status_code == 422


def test_old_unit_thresholds_reset_on_start(client):
    """Thresholds saved as dB / ppm would alarm forever (smoke 20 vs ADC ~400) or never (noise 65 dBFS)."""
    from backend import database
    with connect() as db:
        data = json.loads(db.execute("SELECT data FROM settings WHERE id=1").fetchone()["data"])
        data["thresholds"]["noise"]["value"], data["thresholds"]["smoke"]["value"] = 65, 20
        db.execute("UPDATE settings SET data=? WHERE id=1", (json.dumps(data),))
    database.initialize()
    thresholds = database.get_settings()["thresholds"]
    assert (thresholds["noise"]["value"], thresholds["smoke"]["value"]) == (-20, 1500)


def test_websocket_stream_and_static_assets(client):
    with client.websocket_connect("/ws/realtime") as socket:
        first = socket.receive_json()
        assert first["type"] == "snapshot" and len(first["rooms"]) == 2
        socket.send_text("ping")
        second = socket.receive_json()
        assert first["rooms"][0]["updated_at"] != second["rooms"][0]["updated_at"]
    for url in ("/", "/rooms.html", "/camera.html", "/history.html", "/alerts.html", "/settings.html", "/vendor/chart.umd.min.js", "/css/style.css"):
        assert client.get(url).status_code == 200


# Real payloads from the Pi/ESP32 contract (board SC-94A990D2E0BC, firmware 0.3.0-app); nothing is published.
TELEMETRY = {"device_id": "SC-94A990D2E0BC", "room_id": "room1", "firmware": "0.3.0-app",
             "temperature": 32.99, "humidity": 69.39, "light": 115.00, "noise_db_relative": -43.4,
             "mq2_raw": 690, "mq2_adc_voltage": 0.639, "mq2_warming_up": False, "mq2_warmup_remaining_s": 0,
             "relay1": False, "relay2": False, "speaker": "idle", "wifi_rssi": -59, "uptime": 402,
             "sensors": {"sht31": True, "bh1750": True, "mq2": True, "inmp441": True}}


class FakeEsp32:
    """Stands in for paho plus a board with AUTO/MANUAL firmware: records publishes and answers on
    school/<room>/ack and school/<room>/state. Nothing reaches a real broker.

    behaviour: "normal", "reject" (success false), "silent" (no ACK), "ack_only" (ACK but no state for a mode change),
    "old_firmware" (0.3.0-app: rejects "mode" with unknown_field).
    """

    def __init__(self, bridge):
        self.bridge, self.sent, self.behaviour = bridge, [], "normal"
        self.mode = {"room1": "manual", "room2": "manual"}
        self.relays = {room: {"relay1": False, "relay2": False} for room in self.mode}

    def publish(self, topic, payload, qos, retain):
        command, room = json.loads(payload), topic.split("/")[1]
        self.sent.append((topic, command, qos, retain, len(payload)))
        if self.behaviour == "silent":
            return
        ack = {"command_id": command["command_id"], "success": True, "duplicate": False, "error": None}
        if self.behaviour == "reject" or (self.behaviour == "old_firmware" and "mode" in command):
            ack.update(success=False, error="board_not_ready" if self.behaviour == "reject" else "unknown_field")
        elif "mode" in command:
            self.mode[room] = command["mode"]
        else:
            self.relays[room].update({k: v for k, v in command.items() if k in ("relay1", "relay2")})
        self.bridge.receive("school/%s/ack" % room, dict(ack, speaker="idle", **self.relays[room]))
        if ack["success"] and "mode" in command and self.behaviour != "ack_only":
            self.bridge.receive("school/%s/state" % room, dict(self.state(room), last_control_source="dashboard"))

    def state(self, room):
        return dict({"room_id": room, "mode": self.mode[room], "automation_enabled": self.mode[room] == "auto"}, **self.relays[room])


@pytest.fixture
def board(client, monkeypatch):
    """Real-device mode (MOCK off) wired to FakeEsp32, both rooms online through a fresh gateway status."""
    import copy
    from backend import config
    from backend.mqtt_client import bridge
    from backend.services import room_service
    previous = copy.deepcopy(room_service.states)
    fake = FakeEsp32(bridge)
    monkeypatch.setattr(config, "MOCK_MODE", False)
    monkeypatch.setattr(config, "COMMAND_TIMEOUT", 0.3)
    monkeypatch.setattr(bridge, "client", fake)
    monkeypatch.setattr(bridge, "connected", True)
    monkeypatch.setattr(bridge, "gateway", {"online": True, "rooms": {room: {"online": True, "last_seen_seconds": 0} for room in fake.mode}})
    monkeypatch.setattr(bridge, "gateway_rx", float("inf"))  # stays fresh for the whole test
    for room_id, room in room_service.states.items():
        room.update(online=True, mode="manual", **fake.relays[room_id])
    yield fake
    room_service.states.update(previous)


def test_esp32_telemetry_maps_real_fields_and_failed_sensors(client):
    import copy
    from backend.mqtt_client import MQTTBridge
    from backend.services import room_service
    previous = copy.deepcopy(room_service.states)
    adapter, room = MQTTBridge(), room_service.states["room1"]
    try:
        adapter.receive("school/room1/telemetry", TELEMETRY)
        assert (room["temperature"], room["humidity"], room["light"]) == (32.99, 69.39, 115.0)
        assert (room["noise"], room["smoke"], room["relay1"], room["speaker"]) == (-43.4, 690, False, False)
        # SHT31 failure: the board sends null and flags the sensor; the UI must show "—", not the old value.
        adapter.receive("school/room1/telemetry", dict(TELEMETRY, temperature=None, humidity=None,
                                                        sensors=dict(TELEMETRY["sensors"], sht31=False)))
        assert room["temperature"] is None and room["humidity"] is None and room["light"] == 115.0
        adapter.receive("school/room1/telemetry", dict(TELEMETRY, mq2_warming_up=True, mq2_warmup_remaining_s=40))
        assert room["smoke"] is None
    finally:
        room_service.states.update(previous)


# Spec cases 1–14 against FakeEsp32. End-to-end PASS still needs the real ESP32 and Pi.

def test_auto_to_manual_and_back_waits_for_board_state(client, board):
    from backend.services import room_service
    board.mode["room1"] = room_service.states["room1"]["mode"] = "auto"
    response = client.post("/api/rooms/room1/mode", json={"mode": "manual"})
    assert response.status_code == 200 and response.json()["status"] == "confirmed"
    assert response.json()["room"]["mode"] == "manual"
    topic, command, qos, retain, size = board.sent[-1]
    assert topic == "school/room1/control" and qos == 1 and retain is False and size <= 512
    assert set(command) == {"command_id", "mode"} and command["mode"] == "manual"
    assert client.post("/api/rooms/room1/mode", json={"mode": "auto"}).json()["room"]["mode"] == "auto"
    assert board.sent[-1][1]["command_id"] != command["command_id"]  # a fresh id per command
    assert client.post("/api/rooms/room1/mode", json={"mode": "presentation"}).status_code == 422


def test_manual_relay_commands_confirmed_by_ack(client, board):
    import re
    on = client.post("/api/rooms/room1/relays", json={"relay1": True})
    assert on.status_code == 200 and on.json()["room"]["relay1"] is True
    board.relays["room1"]["relay2"] = True
    off = client.post("/api/rooms/room1/relays", json={"relay2": False})
    assert off.status_code == 200 and off.json()["room"]["relay2"] is False
    commands = [sent[1] for sent in board.sent]
    assert [set(c) for c in commands] == [{"command_id", "relay1"}, {"command_id", "relay2"}]
    assert all(re.fullmatch(r"[A-Za-z0-9_-]+", c["command_id"]) for c in commands)
    kinds = [e["type"] for e in client.get("/api/rooms/room1/events").json()]
    assert kinds.count("command_result") >= 2 and "relay_changed" in kinds


def test_relays_locked_in_auto_and_never_switch_mode(client, board):
    from backend.services import room_service
    board.mode["room1"] = room_service.states["room1"]["mode"] = "auto"
    response = client.post("/api/rooms/room1/relays", json={"relay1": True})
    assert response.status_code == 409 and "MANUAL" in response.json()["detail"]
    assert board.sent == [] and room_service.states["room1"]["mode"] == "auto"


def test_ack_failure_and_old_firmware_are_reported(client, board):
    board.behaviour = "reject"
    response = client.post("/api/rooms/room1/relays", json={"relay1": True})
    assert response.status_code == 502 and "board chưa sẵn sàng" in response.json()["detail"]
    board.behaviour = "old_firmware"  # 0.3.0-app answers unknown_field to {"mode": ...}
    response = client.post("/api/rooms/room1/mode", json={"mode": "auto"})
    assert response.status_code == 502 and "chưa hỗ trợ" in response.json()["detail"]


def test_ack_timeout_is_not_retried_and_state_is_kept(client, board):
    from backend.services import room_service
    board.behaviour = "silent"
    response = client.post("/api/rooms/room1/relays", json={"relay1": True})
    assert response.status_code == 504 and len(board.sent) == 1
    assert room_service.states["room1"]["relay1"] is False  # nothing confirmed, nothing changed
    board.behaviour = "ack_only"  # ACK success, but the board never reports the new mode
    response = client.post("/api/rooms/room1/mode", json={"mode": "auto"})
    assert response.status_code == 504 and "chưa báo trạng thái mới" in response.json()["detail"]
    statuses = [e["data"]["status"] for e in client.get("/api/rooms/room1/events").json() if e["type"] == "command_result"]
    assert statuses[:2] == ["unconfirmed", "timeout"]


def test_offline_or_stale_room_gets_no_command(client, board):
    from backend.mqtt_client import bridge
    from backend.services import room_service
    bridge.gateway["rooms"]["room1"]["online"] = False
    bridge.check_online()
    assert client.post("/api/rooms/room1/relays", json={"relay1": True}).status_code == 503
    # Gateway silent for longer than OFFLINE_TIMEOUT: every room is unknown, not "still on".
    bridge.gateway_rx = float("-inf")
    bridge.check_online()
    assert not room_service.states["room2"]["online"] and room_service.states["room2"]["paired"] is None
    assert client.post("/api/rooms/room2/relays", json={"relay2": True}).status_code == 503
    assert board.sent == []


def test_mqtt_drop_fails_pending_and_old_controls_are_not_replayed(client):
    import asyncio
    import threading
    from collections import OrderedDict
    from types import SimpleNamespace
    from backend.mqtt_client import MQTTBridge, SUBSCRIPTIONS

    async def scenario():
        adapter = MQTTBridge()
        adapter.connected, adapter.loop = True, asyncio.get_running_loop()
        adapter.client = SimpleNamespace(publish=lambda *args, **kwargs: None)
        waiting = asyncio.ensure_future(adapter.command("room1", {"relay1": True}))
        await asyncio.sleep(0.05)
        adapter.on_disconnect(None, None, None, 7, None)  # broker restarted while waiting
        result = await waiting
        assert result["status"] == "rejected" and result["ack"]["error"] == "mqtt_disconnected"
        assert not adapter.connected and (await adapter.command("room1", {"relay1": True}))["status"] == "offline"
    asyncio.run(scenario())
    # On reconnect paho would resend unacknowledged QoS 1 publishes right after on_connect.
    subscribed = []
    paho = SimpleNamespace(_out_message_mutex=threading.RLock(), subscribe=lambda topic, qos: subscribed.append(topic),
                           _out_messages=OrderedDict([(1, SimpleNamespace(topic="school/room1/control")),
                                                      (2, SimpleNamespace(topic="school/ai/room1/count"))]))
    adapter = MQTTBridge()
    adapter.on_connect(paho, None, None, 0, None)
    assert list(paho._out_messages) == [2] and subscribed == list(SUBSCRIPTIONS)


def test_backend_restart_restores_retained_state_without_claiming_fresh(client):
    import copy
    from backend.mqtt_client import MQTTBridge
    from backend.services import room_service
    previous = copy.deepcopy(room_service.states)
    room = room_service.states["room1"]
    room.update(mode=None, relay1=None, relay2=None, last_seen=None, online=False)
    events_before = len(client.get("/api/rooms/room1/events?limit=200").json())
    try:
        adapter = MQTTBridge()  # a restarted backend: retained copies arrive first
        adapter.receive("school/room1/state", {"room_id": "room1", "mode": "auto", "relay1": True, "relay2": False,
                                               "last_control_source": "auto", "timestamp": 1790000000}, retained=True)
        assert (room["mode"], room["relay1"], room["last_control_source"]) == ("auto", True, "auto")
        assert room["last_seen"] is None and room["online"] is False  # presence still comes from the gateway
        adapter.check_online()  # no gateway status yet
        assert room["online"] is False
        assert len(client.get("/api/rooms/room1/events?limit=200").json()) == events_before
    finally:
        room_service.states.update(previous)


def test_physical_button_change_is_pushed_and_logged(client, board):
    from backend.mqtt_client import bridge
    from backend.services import room_service
    bridge.dirty = False
    bridge.receive("school/room1/state", {"room_id": "room1", "mode": "manual", "relay1": True, "relay2": False,
                                          "last_control_source": "button", "timestamp": 1790000000})
    room = room_service.states["room1"]
    assert room["relay1"] is True and room["last_control_source"] == "button" and bridge.dirty
    latest = client.get("/api/rooms/room1/events").json()[0]
    assert (latest["type"], latest["source"], latest["data"]) == ("relay_changed", "button", {"relay1": True})
    # Firmware without the state topic: a relay flip in telemetry is credited to the ESP32.
    bridge.receive("school/room1/telemetry", dict(TELEMETRY, relay2=True))
    assert room["relay2"] is True and room["last_control_source"] == "esp32"


def test_smoke_siren_repeats_until_muted_then_rearms(client, board, monkeypatch):
    """Firmware 0.3.0-app only plays a 0.9 s "warning": the PC replays it while smoke is high, until muted."""
    import time
    from backend.services import room_service, smoke_alarm
    monkeypatch.setattr(smoke_alarm, "get_settings", lambda: {"thresholds": {"smoke": {"value": 1500, "enabled": True}}})
    room = room_service.states["room1"]
    room_service.states["room2"]["smoke"] = 500

    def sirens(target="room1"):
        return [c for t, c, *_ in board.sent if t == "school/%s/control" % target and c.get("speaker") == "warning"]

    def wait(check, timeout=5):
        end = time.monotonic() + timeout
        while not check():
            assert time.monotonic() < end
            time.sleep(0.05)

    room["smoke"] = 600
    assert client.post("/api/rooms/room1/alarm/mute").status_code == 409  # nothing to mute
    room["smoke"] = 2000
    wait(lambda: len(sirens()) >= 3)  # replayed back to back
    assert not sirens("room2")
    assert client.post("/api/rooms/room1/alarm/mute").json()["room"]["alarm_muted"] is True
    time.sleep(0.3)
    count = len(sirens())
    time.sleep(1.5)
    assert len(sirens()) == count  # silent after mute
    room["smoke"] = 1400  # between 90 % and 100 % of the threshold: same alarm, the mute holds
    time.sleep(0.5)
    assert room["smoke_alarm"] and room["alarm_muted"] and len(sirens()) == count
    room["smoke"] = 600
    wait(lambda: not room["smoke_alarm"])
    assert room["alarm_muted"] is False
    room["smoke"] = 2000  # smoke again later: the siren sounds again
    wait(lambda: len(sirens()) > count)
    room["smoke"] = 600
    wait(lambda: not room["smoke_alarm"])


def test_rooms_are_independent(client, board):
    import asyncio
    from backend.mqtt_client import bridge
    from backend.services import room_service
    assert client.post("/api/rooms/room2/mode", json={"mode": "auto"}).status_code == 200
    assert room_service.states["room1"]["mode"] == "manual"
    assert client.post("/api/rooms/room1/relays", json={"relay1": True}).status_code == 200
    assert client.post("/api/rooms/room2/relays", json={"relay1": True}).status_code == 409
    assert room_service.states["room2"]["relay1"] is False

    async def cross_room_ack():
        board.behaviour = "silent"
        waiting = asyncio.ensure_future(bridge.command("room1", {"relay2": True}))
        await asyncio.sleep(0.05)
        command_id = board.sent[-1][1]["command_id"]
        bridge.receive("school/room2/ack", {"command_id": command_id, "success": True, "relay2": True})
        return await waiting
    assert asyncio.run(cross_room_ack())["status"] == "timeout"  # an ACK from another room never counts


def test_login_roles_and_room_permissions(client, monkeypatch, tmp_path):
    from backend import auth, config
    monkeypatch.setattr(config, "AUTH_ENABLED", True)
    monkeypatch.setattr(config, "USERS_FILE", tmp_path / "users.json")
    auth.save_users({"boss": {"role": "admin", "rooms": [], "password": auth.hash_password("admin-pass-1")},
                     "teacher": {"role": "controller", "rooms": ["room1"], "password": auth.hash_password("teach-pass-1")},
                     "guest": {"role": "viewer", "rooms": [], "password": auth.hash_password("guest-pass-1")}})
    client.cookies.clear()
    try:
        assert client.get("/api/rooms").status_code == 401
        with client.websocket_connect("/ws/realtime") as socket:
            assert socket.receive()["code"] == 4401
        assert client.post("/api/auth/login", json={"username": "guest", "password": "wrong"}).status_code == 401
        assert client.post("/api/auth/login", json={"username": "guest", "password": "guest-pass-1"}).status_code == 200
        assert client.get("/api/rooms").status_code == 200
        assert client.post("/api/rooms/room1/relays", json={"relay1": True}).status_code == 403
        assert client.post("/api/rooms/room1/mode", json={"mode": "auto"}).status_code == 403
        client.post("/api/auth/login", json={"username": "teacher", "password": "teach-pass-1"})
        assert client.get("/api/auth/me").json()["rooms"] == ["room1"]
        assert client.post("/api/rooms/room2/relays", json={"relay1": True}).status_code == 403
        assert client.post("/api/rooms/room1/relays", json={"relay1": True}).status_code == 200  # mock board
        settings = client.get("/api/settings").json()
        assert client.put("/api/settings", json=settings).status_code == 403
        client.post("/api/auth/logout")
        assert client.get("/api/rooms").status_code == 401
        client.cookies.set(auth.COOKIE, "forged")
        assert client.get("/api/rooms").status_code == 401
    finally:
        client.cookies.clear()


def test_history_is_throttled_and_old_rows_expire(client):
    from datetime import datetime, timedelta, timezone
    from backend.services import room_service
    room = room_service.states["room2"]
    with connect() as db:
        before = db.execute("SELECT COUNT(*) FROM sensor_data WHERE room_id='room2'").fetchone()[0]
    room_service._history_at.pop("room2", None)
    room_service.persist(room)
    room_service.persist(room)  # 2 s later in real life: no second row inside HISTORY_INTERVAL
    old = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM sensor_data WHERE room_id='room2'").fetchone()[0] == before + 1
        db.execute("INSERT INTO sensor_data(room_id,temperature,created_at) VALUES ('room2',20,?)", (old,))
        db.execute("INSERT INTO events(room_id,type,created_at) VALUES ('room2','relay_changed',?)", (old,))
    room_service.cleanup()
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM sensor_data WHERE created_at=?", (old,)).fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM events WHERE created_at=?", (old,)).fetchone()[0] == 0


def test_pi_gateway_status_drives_room_and_camera_state(client, monkeypatch):
    """Room/camera presence follows school/gateway/status and goes unknown when the Pi goes quiet."""
    import copy
    from backend import config
    from backend.mqtt_client import MQTTBridge
    from backend.services import room_service, camera_service
    previous = copy.deepcopy(room_service.states)
    adapter = MQTTBridge()
    adapter.connected = True
    try:
        adapter.receive("school/gateway/status", {"online": True, "network": {"internet_available": False},
                                                   "rooms": {"room1": {"online": True}, "room2": {"online": False, "last_seen_seconds": None}}})
        adapter.receive("school/camera/room1/status", {"online": True, "webrtc_url": "http://pi.test:8889/classroom1"})
        adapter.check_online()
        assert room_service.states["room1"]["online"] and room_service.states["room1"]["camera_online"]
        assert not room_service.states["room2"]["online"] and not room_service.states["room2"]["camera_online"]
        # last_seen_seconds null: no board has ever reported for room2, which the UI shows as "no device yet".
        assert room_service.states["room1"]["paired"] is True and room_service.states["room2"]["paired"] is False
        adapter.gateway_rx -= config.OFFLINE_TIMEOUT + 1
        adapter.check_online()
        assert not room_service.states["room1"]["online"] and not room_service.states["room1"]["camera_online"]
        adapter.receive("school/gateway/status", {"gateway": "smartclass-pi", "online": False})
        adapter.check_online()
        assert not adapter.gateway_online() and not room_service.states["room1"]["online"]
        assert room_service.states["room2"]["paired"] is None  # unknown while the Pi is down
        monkeypatch.setattr(camera_service.bridge, "cameras", adapter.cameras)
        assert camera_service.camera_config("room1")["webrtc_url"] == "http://pi.test:8889/classroom1"
        # Status URLs carry the Pi's LAN IP; over Tailscale the browser must use PI_HOST instead.
        monkeypatch.setattr(config, "MOCK_MODE", False)
        monkeypatch.setattr(config, "MQTT_HOST", "100.123.47.57")
        assert camera_service.camera_config("room1")["webrtc_url"] == "http://100.123.47.57:8889/classroom1"
    finally:
        room_service.states.update(previous)


def test_ai_results_drive_counts_and_recent_faces(client, monkeypatch):
    """AI metadata sets counts for its room only, records a recognized name once, and clears when AI is gone."""
    import copy
    import time
    from backend.services import ai_service, room_service
    previous = copy.deepcopy(room_service.states)
    monkeypatch.setattr(ai_service, "status", ai_service.status)
    result = {"room_id": "room1", "camera": {"online": True}, "ai": {"yolo": "running"}, "metadata_age_seconds": 0.1,
              "people_count": 3, "recognized_count": 1, "performance": {"processed_frames": 100},
              "people": [{"face": {"status": "known", "identity_state": "confirmed", "name": "Test Person",
                                   "similarity": 0.8, "identity_similarity": 0.8, "student_code": "SV001"}},
                         {"face": {"status": "known", "identity_state": "held", "name": "Held Person", "similarity": 0.2}},
                         {"face": {"status": "unknown"}}]}
    result["ai"]["face_recognition"] = "running"
    result["liveness"] = {"enabled": True, "status": "running", "model": ai_service.LIVENESS_MODEL}
    result["people"][0]["observed"] = True
    result["people"][0]["face"].update(
        detected=True, matched_at=time.time(),
        liveness={"status": "live", "score": 0.99, "threshold": 0.8,
                  "model": ai_service.LIVENESS_MODEL})
    try:
        ai_service.apply(result)
        ai_service.apply(result)
        assert ai_service.status == "online"
        assert (room_service.states["room1"]["people"], room_service.states["room1"]["recognized"]) == (3, 1)
        assert room_service.states["room2"]["people"] == 0
        names = [f["name"] for f in client.get("/api/rooms/room1/faces").json()]
        assert names.count("Test Person") == 1 and "Held Person" not in names
        boxes = json.dumps(ai_service.overlay(result))
        assert "Test Person" in boxes and "SV001" not in boxes and "performance" not in boxes
        ai_service.apply(dict(result, metadata_age_seconds=30))
        assert ai_service.status == "offline" and room_service.states["room1"]["people"] == 0
        ai_service.apply(None)
        assert ai_service.status == "offline"
    finally:
        room_service.states.update(previous)


def test_real_mode_never_fakes_hardware_success(client,monkeypatch):
    import copy
    from backend import config
    from backend.services import room_service
    previous = copy.deepcopy(room_service.states)
    monkeypatch.setattr(config,"MOCK_MODE",False)
    monkeypatch.setattr(room_service,"MOCK_MODE",False)
    try:
        room_service.initialize()
        room = client.get("/api/rooms/room1").json()
        assert room["online"] is False and room["temperature"] is None
        assert room["people"] == 0 and room["camera_online"] is False
        assert client.post("/api/rooms/room1/control",json={"relay1":True}).status_code == 503
        assert client.post("/api/rooms/room1/speaker",json={"speaker":"warning"}).status_code == 503
        system = client.get("/api/system/status").json()
        assert system["mock_mode"] is False and system["services"]["ai"] == "unconfigured"
    finally:
        room_service.states = previous
