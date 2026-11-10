"""Small exact cosine index. EmbeddingStore can be replaced with a vector database."""

import logging
import threading
from typing import Protocol

import numpy as np

from ai.database.database import Database
from ai.recognition.face_detector import normalize

log = logging.getLogger(__name__)


class EmbeddingStore(Protocol):
    def embedding_rows(self, model: str) -> list[dict]: ...


class SQLiteEmbeddingStore:
    def __init__(self, database: Database) -> None:
        self.database = database

    def embedding_rows(self, model: str) -> list[dict]:
        with self.database.connect() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT p.id AS person_id,p.student_code,p.name,e.embedding FROM face_embeddings e "
                "JOIN persons p ON e.person_id=p.id WHERE e.model=? ORDER BY e.id", (model,),
            )]


class FaceDatabase:
    def __init__(self, store: EmbeddingStore, model: str) -> None:
        self.store, self.model = store, model
        self._lock = threading.Lock()
        self._rows: list[dict] = []
        self._vectors = np.empty((0, 512), dtype=np.float32)
        self.generation = 0

    def refresh(self) -> None:
        # Clear first: a successful privacy deletion must not leave a stale identity cached
        # if the database subsequently fails while reloading the remaining people.
        with self._lock:
            self._rows = []
            self._vectors = np.empty((0, 512), dtype=np.float32)
            self.generation += 1
        rows, vectors = [], []
        for row in self.store.embedding_rows(self.model):
            try:
                vectors.append(normalize(np.frombuffer(row["embedding"], dtype="<f4")))
                rows.append({key: row[key] for key in ("person_id", "student_code", "name")})
            except ValueError:
                log.error("Ignoring invalid embedding for person %s", row["person_id"])
        with self._lock:
            self._rows = rows
            self._vectors = np.stack(vectors) if vectors else np.empty((0, 512), np.float32)
        log.info("Face database loaded: %s persons", len({r["person_id"] for r in rows}))

    def match(self, embedding: np.ndarray, threshold: float) -> dict:
        return self.match_with_evidence(embedding, threshold)[0]

    def match_with_evidence(self, embedding: np.ndarray, threshold: float) -> tuple:
        vector = normalize(embedding)
        with self._lock:
            if not self._rows:
                return ({"detected": True, "name": "Unknown", "person_id": None,
                         "student_code": None, "similarity": 0.0, "status": "unknown"}, None, 0.0)
            scores = self._vectors @ vector
            index = int(np.argmax(scores))
            similarity = float(np.clip(scores[index], -1, 1))
            person = self._rows[index].copy()
            # Competing samples of the same person are not competing identities.
            alternatives = [float(score) for row, score in zip(self._rows, scores, strict=True)
                            if row["person_id"] != person["person_id"]]
            margin = similarity - max(alternatives) if alternatives else 1.0
        known = similarity >= threshold
        result = {"detected": True, "name": person["name"] if known else "Unknown",
                  "person_id": person["person_id"] if known else None,
                  "student_code": person["student_code"] if known else None,
                  "similarity": similarity, "status": "known" if known else "unknown"}
        return result, person["person_id"], margin
