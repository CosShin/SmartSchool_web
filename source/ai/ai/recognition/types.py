from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class FaceObservation:
    payload: dict
    embedding: np.ndarray | None
    candidate_id: int | None
    margin: float
