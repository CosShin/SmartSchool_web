"""Offline Face Library registration using the same implementation as the HTTP API."""

import argparse
import json

from ai.config import Settings
from ai.database.database import Database
from ai.recognition.face_database import FaceDatabase, SQLiteEmbeddingStore
from ai.recognition.face_detector import FaceDetector
from ai.recognition.face_registration import FaceRegistration, RegistrationError
from ai.utils.logger import configure_logging


def main():
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--student-id", required=True)
    parser.add_argument("--folder", type=Path, required=True)
    args = parser.parse_args()
    cfg = Settings()
    configure_logging(cfg.log_level)
    if not cfg.enable_face_recognition:
        parser.error("ENABLE_FACE_RECOGNITION is false")
    files = sorted(p for p in args.folder.iterdir()
                   if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
    if not 3 <= len(files) <= 10:
        parser.error("Folder must contain 3–10 image files")
    database = Database(cfg.data_dir / "classroom.sqlite3")
    gallery = FaceDatabase(SQLiteEmbeddingStore(database), cfg.face_model)
    registration = FaceRegistration(cfg, database, FaceDetector(cfg), gallery)
    photos = []
    for path in files:
        with path.open("rb") as stream:
            photos.append((path.name, stream.read(cfg.max_photo_bytes + 1)))
    try:
        result = registration.register(args.name, args.student_id, photos)
    except RegistrationError as exc:
        print(json.dumps({"success": False, "detail": str(exc), "rejected": exc.rejected}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
