from ai.recognition.liveness import MODEL_ID


def live_pad():
    return {"status": "live", "score": 0.99, "threshold": 0.8,
            "model": MODEL_ID, "reason": None}
