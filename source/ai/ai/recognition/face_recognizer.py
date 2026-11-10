"""One-to-one geometric association of same-frame faces and visible person tracks."""

import time

from ai.detection.types import TrackObservation
from ai.recognition.face_database import FaceDatabase
from ai.recognition.face_detector import FaceDetector
from ai.recognition.liveness import passed
from ai.recognition.types import FaceObservation


class FaceRecognizer:
    def __init__(self, detector: FaceDetector, gallery: FaceDatabase, threshold: float) -> None:
        self.detector, self.gallery, self.threshold = detector, gallery, threshold

    def recognize(self, frame, observations: list[TrackObservation]) -> tuple[dict, int]:
        faces = self.detector.detect(frame)
        candidates = []
        for index, face in enumerate(faces):
            fx1, fy1, fx2, fy2 = face.bbox
            cx, cy = (fx1 + fx2) / 2, (fy1 + fy2) / 2
            for person in observations:
                x1, y1, x2, y2 = person.bbox
                if x1 <= cx <= x2 and y1 <= cy <= y1 + (y2 - y1) * 0.65:
                    # Prefer the closest expected head position; ties favor a tighter body box.
                    score = ((cx - (x1 + x2) / 2) / max(x2 - x1, 1))**2
                    score += ((cy - y1) / max(y2 - y1, 1) - 0.15)**2
                    candidates.append((score, index, person.track_id))
        matches, used_faces, used_tracks = {}, set(), set()
        height, width = frame.shape[:2]
        for _, index, track_id in sorted(candidates):
            if index in used_faces or track_id in used_tracks:
                continue
            face = faces[index]
            if passed(face.liveness) and face.embedding is not None:
                result, candidate_id, margin = self.gallery.match_with_evidence(
                    face.embedding, self.threshold
                )
            else:
                result = {"detected": True, "name": None, "person_id": None,
                          "student_code": None, "similarity": None,
                          "status": ("spoof" if (face.liveness or {}).get("status") == "spoof"
                                     else "liveness_rejected")}
                candidate_id, margin = None, 0.0
            x1, y1, x2, y2 = face.bbox
            x1, x2 = max(0, x1), min(width, x2)
            y1, y2 = max(0, y1), min(height, y2)
            result.update({
                "bbox": {"x": x1 / width, "y": y1 / height,
                         "w": max(0, x2 - x1) / width, "h": max(0, y2 - y1) / height},
                "detection_confidence": face.confidence, "matched_at": time.time(),
                "liveness": face.liveness,
            })
            matches[track_id] = FaceObservation(result, face.embedding, candidate_id, margin)
            used_faces.add(index)
            used_tracks.add(track_id)
        return matches, len(faces) - len(used_faces)
