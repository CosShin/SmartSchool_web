"""Temporal identity confirmation and bounded holds, scoped to a single body track.

Live anchors are kept only in RAM and updated only after strong gallery matches.
Weak matches never train a model or mutate the persistent Face Library.
"""

import copy
from dataclasses import dataclass

import numpy as np

from ai.config import Settings
from ai.recognition.face_detector import normalize
from ai.recognition.liveness import passed
from ai.recognition.types import FaceObservation


@dataclass
class IdentityState:
    identity: dict | None = None
    anchor: np.ndarray | None = None
    latest: FaceObservation | None = None
    last_box: dict | None = None
    observed_at: float = float("-inf")
    supported_at: float = float("-inf")
    supported_wall_time: float = 0.0
    support_similarity: float | None = None
    source: str = "unknown"
    pending_id: int | None = None
    pending_hits: int = 0


class FaceStabilizer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._tracks: dict[int, IdentityState] = {}

    def reset(self) -> None:
        self._tracks.clear()

    def retain(self, ids: set[int]) -> None:
        self._tracks = {key: state for key, state in self._tracks.items() if key in ids}

    def _expired(self, state, now) -> bool:
        return now - state.supported_at >= self.settings.face_identity_hold_seconds

    @staticmethod
    def _jumped(previous, current) -> bool:
        if previous is None or current is None:
            return False
        distance = np.hypot(
            current["x"] + current["w"] / 2 - previous["x"] - previous["w"] / 2,
            current["y"] + current["h"] / 2 - previous["y"] - previous["h"] / 2,
        )
        return distance > 1.5 * max(previous["w"], previous["h"], current["w"], current["h"])

    def observe(self, track_id: int, observation: FaceObservation | None, now: float) -> None:
        cfg = self.settings
        state = self._tracks.setdefault(track_id, IdentityState())
        if state.identity is not None and self._expired(state, now):
            state = self._tracks[track_id] = IdentityState()
        if observation is None:
            state.latest = None
            state.pending_id, state.pending_hits = None, 0
            state.source = "held"
            return
        raw = observation.payload
        if (raw.get("status") in {"spoof", "liveness_rejected"}
                or not passed(raw.get("liveness")) or observation.embedding is None):
            # A photo appearing over a verified track immediately invalidates all old identity.
            blocked = copy.deepcopy(raw)
            if passed(blocked.get("liveness")):
                blocked["liveness"].update(status="inconclusive", score=None,
                                           reason="embedding_unavailable")
            blocked.update(name=None, person_id=None, student_code=None, similarity=None)
            observation = FaceObservation(blocked, None, None, 0.0)
            self._tracks[track_id] = IdentityState(latest=observation, observed_at=now)
            return
        vector = normalize(observation.embedding)
        anchor_similarity = (float(np.clip(state.anchor @ vector, -1, 1))
                             if state.anchor is not None else None)
        # Never hold an old name over a contradictory face or abrupt face/body reassociation.
        if state.identity and (
            (raw["status"] == "known" and raw["person_id"] != state.identity["person_id"])
            or (anchor_similarity is not None and anchor_similarity < cfg.face_reject_threshold)
            or self._jumped(state.last_box, raw.get("bbox"))
        ):
            state = self._tracks[track_id] = IdentityState()
            anchor_similarity = None
        previous_time = state.observed_at
        state.latest, state.observed_at = observation, now
        state.last_box = raw.get("bbox")
        confirm_threshold = max(cfg.face_match_threshold, cfg.face_confirm_threshold)
        unambiguous = observation.margin >= cfg.face_match_margin
        gallery_known = raw["status"] == "known" and unambiguous
        if state.identity is None:
            if gallery_known and raw["similarity"] >= confirm_threshold:
                if (state.pending_id == raw["person_id"]
                        and now - previous_time < cfg.face_identity_hold_seconds):
                    state.pending_hits += 1
                else:
                    state.pending_id, state.pending_hits = raw["person_id"], 1
                if state.pending_hits >= cfg.face_confirm_frames:
                    state.identity = {
                        key: raw[key] for key in ("name", "person_id", "student_code")
                    }
                    state.anchor = vector.copy()
            else:
                state.pending_id, state.pending_hits = None, 0
            if state.identity is None:
                return
        if gallery_known and raw["person_id"] == state.identity["person_id"]:
            state.supported_at = now
            state.supported_wall_time = raw["matched_at"]
            state.support_similarity = raw["similarity"]
            state.source = "confirmed"
            if raw["similarity"] >= confirm_threshold:
                state.anchor = vector.copy()
        elif (observation.candidate_id == state.identity["person_id"]
              and raw["similarity"] >= min(cfg.face_keep_threshold, cfg.face_match_threshold)
              and anchor_similarity is not None and anchor_similarity >= cfg.face_anchor_threshold):
            # A strong match to a previously verified live face supports a mild head turn.
            # The anchor stays fixed here; weak gallery scores cannot cause adaptive drift.
            state.supported_at = now
            state.supported_wall_time = raw["matched_at"]
            state.support_similarity = anchor_similarity
            state.source = "tracking"
        else:
            state.source = "held"  # does not refresh the deadline

    def face(self, track_id: int, now: float) -> dict | None:
        state = self._tracks.get(track_id)
        if state is None:
            return None
        if state.identity and self._expired(state, now):
            state.identity = state.anchor = None
            state.pending_id, state.pending_hits = None, 0
        fresh = (state.latest is not None
                 and now - state.observed_at < self.settings.face_cache_seconds)
        result = copy.deepcopy(state.latest.payload) if fresh else {
            "detected": False, "name": None, "person_id": None, "student_code": None,
            "similarity": None, "status": "not_detected", "matched_at": None,
        }
        result["match_status"] = result["status"]
        if fresh and not passed(result.get("liveness")):
            result.update(status="spoof" if (result.get("liveness") or {}).get("status")
                          == "spoof" else "liveness_rejected", name=None, person_id=None,
                          student_code=None, similarity=None, identity_state="blocked")
            return result
        if state.identity:
            result.update(state.identity)
            result.update(
                status="known", identity_state=state.source if fresh else "held",
                identity_similarity=state.support_similarity,
                identity_expires_at=state.supported_wall_time
                + self.settings.face_identity_hold_seconds,
            )
        elif fresh:
            result.update(status="unknown", name="Unknown", person_id=None, student_code=None,
                          identity_state="confirming" if state.pending_hits else "unknown")
        return result
