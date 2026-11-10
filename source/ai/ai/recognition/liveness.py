"""Fail-closed PAD decisions, kept separate from identity similarity."""

import math

MODEL_SHA256 = "87a9ac1dbb16a61eec212957e5095e62a8769c1e188af9b0198f253302c4afdb"
MODEL_ID = f"insightface-rgb:{MODEL_SHA256[:12]}"


def number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def decision(result, threshold: float) -> dict:
    """Translate SDK output; missing/malformed results can never become live."""
    output = {"status": "inconclusive", "score": None, "threshold": threshold,
              "model": MODEL_ID, "reason": "unavailable"}
    if not isinstance(result, dict):
        return output
    if result.get("status") == "input_rejected":
        return dict(output, reason="face_out_of_frame")
    score = result.get("live_score")
    live = result.get("is_live")
    if (result.get("status") != "ok" or not number(score) or not 0 <= score <= 1
            or not isinstance(live, bool) or live != (score >= threshold)):
        return dict(output, reason="invalid_result")
    return dict(output, status="live" if live else "spoof", score=float(score),
                reason=None if live else "presentation_attack")


def passed(result) -> bool:
    if not isinstance(result, dict):
        return False
    score, threshold = result.get("score"), result.get("threshold")
    return (result.get("status") == "live" and result.get("model") == MODEL_ID
            and number(score) and number(threshold) and 0 < threshold <= score <= 1)


def fresh_live(face, now: float, max_age: float) -> bool:
    captured = face.get("matched_at")
    return (face.get("status") in {"known", "unknown"} and face.get("detected") is True
            and passed(face.get("liveness"))
            and number(captured) and 0 <= now - captured < max_age)


def verified_identity(face, now: float, max_age: float) -> bool:
    return (face.get("status") == "known" and face.get("identity_state") == "confirmed"
            and fresh_live(face, now, max_age))
