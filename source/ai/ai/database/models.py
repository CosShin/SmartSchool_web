from pydantic import BaseModel, ConfigDict, Field


class PersonCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120, pattern=r".*\S.*")
    student_code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class PersonUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120, pattern=r".*\S.*")


class WebcamRegistrationRequest(PersonCreate):
    samples: int = Field(default=5, ge=3, le=10)
    replace_existing: bool = False


class CameraRegistrationRequest(PersonCreate):
    room_id: str = Field(min_length=1, max_length=64)
    samples: int = Field(default=5, ge=3, le=10)


SCHEMA = """
CREATE TABLE IF NOT EXISTS persons (
    id INTEGER PRIMARY KEY, student_code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS face_embeddings (
    id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    embedding BLOB NOT NULL, image_path TEXT, kind TEXT NOT NULL CHECK(kind IN ('sample','mean')),
    model TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_embeddings_person ON face_embeddings(person_id);
CREATE TABLE IF NOT EXISTS face_events (
    id INTEGER PRIMARY KEY, room_id TEXT NOT NULL,
    person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL, name TEXT NOT NULL, confidence REAL NOT NULL,
    snapshot_path TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_events (
    id INTEGER PRIMARY KEY, room_id TEXT NOT NULL, event_type TEXT NOT NULL,
    value TEXT, metadata TEXT NOT NULL, person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_room_time ON ai_events(room_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_faces_room_time ON face_events(room_id, id DESC);
PRAGMA user_version=1;
"""
