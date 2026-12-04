"""Smoke siren driven from the PC.

Firmware 0.3.0-app has no local alarm and its longest sound is the 0.9 s "warning", so while smoke is over the
threshold the dashboard replays it back to back until someone mutes it.
shortcut: silent if the PC, Wi-Fi, Pi or MQTT is down; move the siren into the firmware for a real fire alarm.
"""
import asyncio
import logging
import time
from .. import config
from ..database import get_settings
from ..mqtt_client import bridge
from .room_service import states, record_event

logger = logging.getLogger(__name__)
REPEAT = 0.9  # seconds: length of the firmware's "warning" sound
CLEAR = 0.9   # the alarm (and its mute) ends below 90 % of the threshold, so a reading hovering at the line cannot re-arm it
_tasks, _sent_at, _status = {}, {}, {}


def tick():
    """Called from the realtime loop every 0.2 s."""
    rule = get_settings()["thresholds"]["smoke"]
    for room_id, room in states.items():
        smoke = room.get("smoke")
        if rule["enabled"] and smoke is not None and smoke > rule["value"]:
            if not room["smoke_alarm"]:
                room["smoke_alarm"] = bridge.dirty = True
                record_event(room_id, "smoke_alarm", "dashboard", smoke=smoke)
        elif room["smoke_alarm"] and (not rule["enabled"] or smoke is None or smoke < rule["value"] * CLEAR):
            room.update(smoke_alarm=False, alarm_muted=False)
            bridge.dirty = True
            if config.MOCK_MODE:
                room["speaker"] = False
        if not room["smoke_alarm"] or room["alarm_muted"] or not room["online"]:
            continue
        if config.MOCK_MODE:
            room["speaker"] = True
            continue
        busy = room_id in _tasks and not _tasks[room_id].done()
        if not busy and time.monotonic() - _sent_at.get(room_id, float("-inf")) >= REPEAT:
            _sent_at[room_id] = time.monotonic()
            _tasks[room_id] = asyncio.create_task(bridge.command(room_id, {"speaker": "warning"}))
            _tasks[room_id].add_done_callback(lambda task, room_id=room_id: _report(room_id, task))


def _report(room_id, task):
    # Log only when the result changes: a board that keeps rejecting would otherwise log every second.
    status = "error" if task.cancelled() or task.exception() else task.result()["status"]
    if status != _status.get(room_id):
        _status[room_id] = status
        (logger.info if status == "confirmed" else logger.warning)("Smoke siren %s: %s", room_id, status)


def mute(room_id, user):
    room = states[room_id]
    if not room["smoke_alarm"]:
        return False
    room["alarm_muted"] = True
    if config.MOCK_MODE:
        room["speaker"] = False
    record_event(room_id, "smoke_alarm_muted", "dashboard", user=user)
    return True
