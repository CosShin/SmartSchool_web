"""Scene-aware event cooldowns; all persistence failures are isolated from inference."""

import json
import logging
import time

from ai.config import Settings
from ai.database.database import Database, utc_now
from ai.events.snapshot_manager import SnapshotManager
from ai.recognition.liveness import fresh_live, verified_identity

log = logging.getLogger(__name__)


class EventManager:
    def __init__(self, settings: Settings, database: Database | None) -> None:
        self.settings, self.database = settings, database
        self.snapshots = SnapshotManager(settings)
        self._session = None
        self._online = None
        self._count = None
        self._tracks: set[int] = set()
        self._identities: dict[int, set[tuple]] = {}
        self._last: dict[tuple, float] = {}
        self._error = None
        self.errors = 0

    def emit(self, event_type: str, value=None, metadata: dict | None = None,
             person: dict | None = None, snapshot_path: str | None = None) -> bool:
        if not self.database:
            return False
        try:
            with self.database.connect() as conn:
                now = utc_now()
                conn.execute(
                    "INSERT INTO ai_events(room_id,event_type,value,metadata,person_id,created_at) "
                    "VALUES(?,?,?,?,?,?)",
                    (self.settings.room_id, event_type, json.dumps(value),
                     json.dumps(metadata or {}),
                     person["face"]["person_id"] if person else None, now),
                )
                if person:
                    face = person["face"]
                    conn.execute(
                        "INSERT INTO face_events(room_id,person_id,track_id,name,confidence,"
                        "snapshot_path,created_at) VALUES(?,?,?,?,?,?,?)",
                        (self.settings.room_id, face["person_id"], person["track_id"],
                         face["name"], face.get("identity_similarity", face["similarity"]),
                         snapshot_path, now),
                    )
            return True
        except Exception:
            self.errors += 1
            log.exception("Event persistence failed; AI processing continues")
            if snapshot_path:
                try:
                    self.snapshots.delete(snapshot_path)
                except OSError:
                    log.exception("Could not remove uncommitted snapshot")
            return False

    def process(self, result: dict, frame=None, *, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        online = result["camera"]["online"]
        if online != self._online:
            self.emit("CAMERA_ONLINE" if online else "CAMERA_OFFLINE")
            self._online = online
        session = result["camera"].get("session")
        if session != self._session:
            self._session = session
            self._tracks.clear()
            self._identities.clear()
            self._last.clear()
        count = result["people_count"]
        if count != self._count:
            self.emit("PEOPLE_COUNT_CHANGED", count, {"previous": self._count})
            self._count = count
        people = result["people"]
        current = {p["track_id"] for p in people}
        for track_id in current - self._tracks:
            self.emit("PERSON_DETECTED", track_id, {"session": session})
        self._tracks = current
        self._identities = {key: value for key, value in self._identities.items() if key in current}
        candidates = {}
        for person in people:
            face = person["face"]
            wall_time = time.time()
            if (not online or person.get("observed") is not True
                    or not fresh_live(face, wall_time, self.settings.face_cache_seconds)
                    or face.get("status") not in {"known", "unknown"}
                    or (face["status"] == "known" and not verified_identity(
                        face, wall_time, self.settings.face_cache_seconds))):
                continue
            if not face.get("detected") or face.get("identity_state") in {"held", "confirming"}:
                continue
            key = (("known", face["person_id"]) if face["status"] == "known"
                   else ("unknown", person["track_id"]))
            # Keep every recently seen identity tied to this live body track. A face
            # alternating around the Known/Unknown threshold must not reset cooldowns.
            self._identities.setdefault(person["track_id"], set()).add(key)
            candidates[key] = person
        present = set().union(*self._identities.values()) if self._identities else set()
        self._last = {key: value for key, value in self._last.items() if key in present}
        for key, person in candidates.items():
            cooldown = (self.settings.face_event_cooldown if key[0] == "known"
                        else self.settings.unknown_event_cooldown)
            if now - self._last.get(key, float("-inf")) >= cooldown:
                # Rate-limit failures too: a database outage must not cause a write/log storm.
                self._last[key] = now
                same_frame = person["face"].get("frame_sequence") == result.get("frame_sequence")
                snapshot = (self.snapshots.save(frame, person["face"], self.settings.room_id)
                            if self.database and same_frame else None)
                self.emit("FACE_RECOGNIZED" if key[0] == "known" else "UNKNOWN_FACE",
                          person["face"].get("identity_similarity", person["face"]["similarity"]),
                          {"track_id": person["track_id"], "session": session,
                           "identity_state": person["face"].get("identity_state"),
                           "gallery_similarity": person["face"]["similarity"],
                           "liveness": person["face"]["liveness"]}, person, snapshot)
        error = (result.get("error"), result.get("face_error"))
        if error != self._error and any(error):
            self.emit("AI_ERROR", metadata={"yolo": error[0], "face": error[1]})
        self._error = error

    def history(self, limit=100, offset=0, room_id=None) -> dict:
        if not self.database:
            raise RuntimeError("Database unavailable")
        where, values = ("WHERE room_id=?", [room_id]) if room_id else ("", [])
        with self.database.connect() as conn:
            events = [dict(row) for row in conn.execute(
                f"SELECT * FROM ai_events {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                (*values, limit, offset),
            )]
            faces = [dict(row) for row in conn.execute(
                f"SELECT * FROM face_events {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                (*values, limit, offset),
            )]
        for event in events:
            event["value"] = json.loads(event["value"]) if event["value"] else None
            event["metadata"] = json.loads(event["metadata"])
        return {"events": events, "face_events": faces}

    def delete_history(self, room_id=None, person_id=None) -> int:
        if not self.database:
            raise RuntimeError("Database unavailable")
        clauses, values = [], []
        for name, value in (("room_id", room_id), ("person_id", person_id)):
            if value is not None:
                clauses.append(f"{name}=?")
                values.append(value)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        with self.database.connect() as conn:
            snapshot_where = (f"{where} AND snapshot_path IS NOT NULL" if where
                              else "WHERE snapshot_path IS NOT NULL")
            paths = [row[0] for row in conn.execute(
                f"SELECT snapshot_path FROM face_events {snapshot_where}", values,
            )]
            count = conn.execute(f"DELETE FROM ai_events {where}", values).rowcount
            conn.execute(f"DELETE FROM face_events {where}", values)
        for path in paths:
            self.snapshots.delete(path)
        return count
