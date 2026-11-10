"""Short-lived SQLite transactions: safe across worker threads and API threads."""

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from ai.database.models import SCHEMA


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=3)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=3000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def persons(self, limit: int = 100, offset: int = 0) -> list[dict]:
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT p.*, (SELECT COUNT(*) FROM face_embeddings e WHERE e.person_id=p.id "
                "AND e.kind='sample') AS photo_count FROM persons p ORDER BY p.id LIMIT ? OFFSET ?",
                (limit, offset),
            )]

    def person(self, person_id: int) -> dict | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM persons WHERE id=?", (person_id,)).fetchone()
            return dict(row) if row else None

    def create_person(self, name: str, student_code: str) -> dict:
        now = utc_now()
        with self.connect() as conn:
            person_id = conn.execute(
                "INSERT INTO persons(student_code,name,created_at,updated_at) VALUES(?,?,?,?)",
                (student_code, name, now, now),
            ).lastrowid
        return self.person(person_id)

    def update_person(self, person_id: int, name: str) -> dict | None:
        with self.connect() as conn:
            conn.execute("UPDATE persons SET name=?, updated_at=? WHERE id=?",
                         (name, utc_now(), person_id))
        return self.person(person_id)
