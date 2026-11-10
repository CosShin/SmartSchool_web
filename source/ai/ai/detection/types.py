from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TrackObservation:
    track_id: int
    bbox: tuple[float, float, float, float]
    confidence: float
