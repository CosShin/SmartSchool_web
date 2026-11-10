"""MQTT adapter for the Pi gateway and ESP32 boards.

The ESP32 is the only authority on relays and AUTO/MANUAL mode. This module applies what the board reports
(telemetry, state, ACK) and never changes a room's actual state on its own; it runs no lighting logic.
"""
import asyncio
import json
import logging
import math
import time
import uuid
from datetime import datetime, timedelta, timezone
from . import config

logger = logging.getLogger(__name__)
SUBSCRIPTIONS = ("school/+/telemetry", "school/+/status", "school/+/state", "school/+/status/detail",
                 "school/+/ack", "school/gateway/status", "school/camera/+/status")
# Room state key -> ESP32 telemetry field (firmware 0.3.0-app). Noise is relative dBFS, smoke the raw MQ-2 ADC.
TELEMETRY_FIELDS = {"temperature": "temperature", "humidity": "humidity", "light": "light",
                    "noise": "noise_db_relative", "smoke": "mq2_raw"}
# Board diagnostics from status/detail and telemetry.
DEVICE_FIELDS = ("device_id", "device_name", "firmware", "ip", "wifi_rssi", "mqtt_connects", "mqtt_dropped", "uptime")
# Optional AUTO details the firmware may add to school/<room>/state; shown only when the board sends them.
AUTOMATION_FIELDS = ("automation_enabled", "automation_status", "automation_reason", "decision_source", "light_lux",
                     "lux_simulated", "brightness_threshold", "hysteresis", "minimum_switch_interval", "last_automation_action")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class MQTTBridge:
    def __init__(self):
        self.client = None
        self.connected = False
        self.loop = None
        self.gateway = {}
        self.gateway_rx = float("-inf")
        self.cameras = {}
        self.pending = {}
        self.room_online = {}
        self.dirty = False  # a relay or mode changed: push a snapshot now instead of at the next 2 s tick

    def start(self, loop):
        if config.MOCK_MODE:
            return
        import paho.mqtt.client as mqtt
        self.loop = loop
        client_id = config.MQTT_CLIENT_ID or "ttl-dashboard-" + uuid.uuid4().hex[:8]
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        if config.MQTT_USERNAME:
            self.client.username_pw_set(config.MQTT_USERNAME, config.MQTT_PASSWORD)
        if config.MQTT_TLS:
            self.client.tls_set()
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.connect_async(config.MQTT_HOST, config.MQTT_PORT, 60)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        self.connected = reason_code == 0
        if not self.connected:
            logger.warning("MQTT connection refused: %s", reason_code)
            return
        self.purge_controls(client)
        for topic in SUBSCRIPTIONS:  # again after every reconnect; retained state/status restore the picture
            client.subscribe(topic, qos=1)

    @staticmethod
    def purge_controls(client):
        """paho re-sends unacknowledged QoS 1 publishes right after on_connect. A control from before the drop has
        already been reported as failed to the user, so it must not reach the board late."""
        queue, lock = getattr(client, "_out_messages", None), getattr(client, "_out_message_mutex", None)
        if queue is None or lock is None:
            return  # shortcut: relies on paho 2.1 internals; without them one dropped control may be resent after reconnect
        with lock:
            for mid in [mid for mid, message in queue.items() if message.topic.endswith("/control")]:
                del queue[mid]

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connected = False
        if self.loop:
            self.loop.call_soon_threadsafe(self.fail_pending)

    def fail_pending(self):
        for _, future in list(self.pending.values()):
            if not future.done():
                future.set_result({"success": False, "error": "mqtt_disconnected"})

    def on_message(self, client, userdata, message):
        try:
            data = json.loads(message.payload.decode("utf-8"))
            if not isinstance(data, dict):
                return
            self.loop.call_soon_threadsafe(self.receive, message.topic, data, bool(message.retain))
        except (ValueError, UnicodeDecodeError):
            logger.warning("Ignored malformed MQTT message on %s", message.topic)

    def receive(self, topic, data, retained=False):
        from .services.room_service import states, persist, record_event
        parts = topic.split("/")
        if topic == "school/gateway/status":
            # PC receive time, not the payload timestamp: the Pi has no RTC and its clock drifts from the PC.
            self.gateway, self.gateway_rx = data, time.monotonic()
            return
        if len(parts) == 4 and parts[1] == "camera":
            self.cameras[parts[2]] = data
            return
        room_id, kind = (parts[1], "/".join(parts[2:])) if len(parts) >= 3 else (None, None)
        if room_id not in states:
            return
        room = states[room_id]
        if kind == "status":
            # Retained copies and the Last-Will carry no timestamp: presence comes from the gateway, keep identity only.
            room["device"].update({k: data[k] for k in ("device_id", "firmware") if k in data})
            return
        if not retained:
            room["last_seen"] = now_iso()
        if kind == "ack":
            target = self.pending.get(data.get("command_id"))
            if target and target[0] == room_id and not target[1].done():
                target[1].set_result(data)
            return
        if kind == "status/detail":
            room["device"].update({k: data[k] for k in DEVICE_FIELDS if k in data})
            return
        if kind not in ("state", "telemetry"):
            return
        before = {key: room.get(key) for key in ("mode", "relay1", "relay2")}
        if kind == "state":
            if data.get("mode") in ("auto", "manual"):
                room["mode"] = data["mode"]
            if isinstance(data.get("last_control_source"), str):
                room["last_control_source"] = data["last_control_source"]
            room["automation"] = {k: data[k] for k in AUTOMATION_FIELDS if k in data}
            room["state_at"] = now_iso()
        for key in ("relay1", "relay2"):
            if isinstance(data.get(key), bool):
                room[key] = data[key]
        if kind == "telemetry":
            for key, field in TELEMETRY_FIELDS.items():
                if field in data:
                    value = data[field]
                    # null means that sensor failed on the board: show "—" rather than the last good value.
                    room[key] = value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None
            room["mq2_warming_up"] = data.get("mq2_warming_up") is True
            if room["mq2_warming_up"]:
                room["smoke"] = None  # MQ-2 readings are meaningless until the heater settles
            if isinstance(data.get("sensors"), dict):
                room["sensors"] = {k: v for k, v in data["sensors"].items() if isinstance(v, bool)}
            room["device"].update({k: data[k] for k in ("firmware", "wifi_rssi", "uptime") if k in data})
            if isinstance(data.get("speaker"), str):
                room["speaker"] = data["speaker"] != "idle"
            persist(room)
        changes = {key: room.get(key) for key in before if room.get(key) != before[key]}
        if changes:
            self.dirty = True
            ours = any(target == room_id for target, _ in self.pending.values())
            if not retained and not ours and all(before[key] is not None for key in changes):
                # The board changed it without a dashboard command: AUTO logic or a physical button.
                if kind == "telemetry":
                    room["last_control_source"] = "esp32"  # telemetry does not say which of the two
                for key, value in changes.items():
                    record_event(room_id, "mode_changed" if key == "mode" else "relay_changed",
                                 room.get("last_control_source"), **{key: value})

    def apply_ack(self, room_id, ack):
        """The ACK reports the board's actual state after it handled the command."""
        from .services.room_service import states
        room = states[room_id]
        for key in ("relay1", "relay2"):
            if isinstance(ack.get(key), bool):
                room[key] = ack[key]
        if ack.get("mode") in ("auto", "manual"):
            room["mode"] = ack["mode"]
        self.dirty = True

    async def command(self, room_id, payload):
        """Publish one control and wait for the board to confirm it; never resends.

        Returns {"status", "command_id", "ack"} where status is "confirmed" (ACK success and the reported state
        matches), "rejected" (ACK success false, or MQTT dropped while waiting), "timeout" (no ACK), "unconfirmed"
        (ACK, but the reported state never matched in time) or "offline" (broker unreachable, nothing sent).
        """
        from .services.room_service import states
        command_id = uuid.uuid4().hex[:12]
        if not self.connected or self.client is None:
            return {"status": "offline", "command_id": command_id, "ack": None}
        loop = asyncio.get_running_loop()
        deadline = loop.time() + config.COMMAND_TIMEOUT
        future = loop.create_future()
        self.pending[command_id] = (room_id, future)
        try:
            # retain stays off: the board rejects retained controls, and a replay would act long after the click.
            self.client.publish("school/" + room_id + "/control", json.dumps(dict(payload, command_id=command_id)), qos=1, retain=False)
            ack = await asyncio.wait_for(future, timeout=config.COMMAND_TIMEOUT)
        except asyncio.TimeoutError:
            return {"status": "timeout", "command_id": command_id, "ack": None}
        finally:
            self.pending.pop(command_id, None)
        if ack.get("success") is not True:
            return {"status": "rejected", "command_id": command_id, "ack": ack}
        self.apply_ack(room_id, ack)
        # Whatever the ACK leaves out (mode on some firmware) has to show up in school/<room>/state before the deadline.
        wanted = {key: value for key, value in payload.items() if key != "speaker"}
        while any(states[room_id].get(key) != value for key, value in wanted.items()):
            if loop.time() >= deadline:
                return {"status": "unconfirmed", "command_id": command_id, "ack": ack}
            await asyncio.sleep(0.1)
        return {"status": "confirmed", "command_id": command_id, "ack": ack}

    def gateway_online(self):
        """Pi publishes every 5 s; silence for OFFLINE_TIMEOUT or an explicit offline/LWT means it is down."""
        return (self.connected and self.gateway.get("online") is True
                and time.monotonic() - self.gateway_rx < config.OFFLINE_TIMEOUT)

    def check_online(self):
        from .services.room_service import states, record_event
        pi = self.gateway_online()
        rooms = self.gateway.get("rooms") or {}
        for room_id, room in states.items():
            # The Pi is the source of truth for room presence; with the Pi down, rooms and cameras are unknown.
            info = rooms.get(room_id) or {}
            room["online"] = pi and info.get("online") is True
            room["camera_online"] = pi and (self.cameras.get(room_id) or {}).get("online") is True
            # last_seen_seconds null: the gateway has never heard from a board for this room (no device yet).
            room["paired"] = (info.get("online") is True or info.get("last_seen_seconds") is not None) if pi else None
            seconds = info.get("last_seen_seconds")
            if pi and room["last_seen"] is None and isinstance(seconds, (int, float)):
                room["last_seen"] = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
            if pi:
                if room_id in self.room_online and self.room_online[room_id] != room["online"]:
                    record_event(room_id, "device_online" if room["online"] else "device_offline", "gateway")
                    self.dirty = True
                self.room_online[room_id] = room["online"]

    def stop(self):
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()


bridge = MQTTBridge()
