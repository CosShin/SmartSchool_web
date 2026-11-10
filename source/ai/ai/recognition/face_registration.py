"""Validate all photos before changing SQLite or the on-disk Face Library."""

import shutil
import threading
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image

from ai.config import Settings
from ai.database.database import Database, utc_now
from ai.database.models import PersonCreate
from ai.recognition.face_database import FaceDatabase
from ai.recognition.face_detector import FaceDetector, normalize
from ai.recognition.liveness import passed


class RegistrationError(ValueError):
    def __init__(self, message: str, rejected: list[dict]):
        super().__init__(message)
        self.rejected = rejected


class DuplicateEnrollment(ValueError):
    pass


@dataclass(frozen=True)
class CapturedFace:
    """Server-created sample from a fresh camera frame, never accepted over HTTP."""
    embedding: np.ndarray
    jpeg: bytes
    liveness: dict
    sequence: int
    session: int


class FaceRegistration:
    def __init__(self, settings: Settings, database: Database, detector: FaceDetector | None,
                 gallery: FaceDatabase) -> None:
        self.settings, self.database = settings, database
        self.detector, self.gallery = detector, gallery
        self.lock = threading.RLock()
        self.root = settings.data_dir.resolve()

    def register(self, name: str, student_code: str, photos: list[tuple[str, bytes]]) -> dict:
        person = PersonCreate(name=name, student_code=student_code)
        name, student_code = person.name.strip(), person.student_code
        if not self.detector:
            raise RuntimeError("Face recognition is disabled or unavailable")
        if not 3 <= len(photos) <= 10:
            raise RegistrationError("Provide 3–10 photos", [])
        valid, rejected = [], []
        for filename, contents in photos:
            reason = None
            image = None
            if len(contents) > self.settings.max_photo_bytes:
                reason = "image_too_large"
            else:
                try:
                    with Image.open(BytesIO(contents)) as header:
                        if header.width * header.height > self.settings.max_photo_pixels:
                            reason = "too_many_pixels"
                    if not reason:
                        image = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
                        if image is None:
                            reason = "invalid_image"
                except (OSError, ValueError, cv2.error, Image.DecompressionBombError):
                    reason = "invalid_image"
            if reason:
                rejected.append({"filename": filename, "reason": reason})
                continue
            faces = self.detector.detect(image)
            if len(faces) != 1:
                rejected.append({"filename": filename,
                                 "reason": "no_face" if not faces else "multiple_faces"})
                continue
            if not passed(faces[0].liveness) or faces[0].embedding is None:
                rejected.append({"filename": filename, "reason": (
                    "liveness_spoof" if (faces[0].liveness or {}).get("status") == "spoof"
                    else "liveness_inconclusive")})
                continue
            ok, encoded = cv2.imencode(".jpg", image)
            if not ok:
                rejected.append({"filename": filename, "reason": "image_encode_failed"})
                continue
            valid.append((faces[0].embedding, encoded.tobytes()))
        if len(valid) < 3:
            raise RegistrationError("At least 3 valid single-face photos are required", rejected)
        return self._persist(person, valid, rejected, len(photos))

    def register_captured(self, name: str, student_code: str,
                          samples: list[CapturedFace], *, replace_existing=False) -> dict:
        person = PersonCreate(name=name, student_code=student_code)
        if not 3 <= len(samples) <= 10:
            raise RegistrationError("Provide 3–10 live camera samples", [])
        if (any(not passed(sample.liveness) or not sample.jpeg for sample in samples)
                or len({sample.session for sample in samples}) != 1
                or len({sample.sequence for sample in samples}) != len(samples)):
            raise RegistrationError("Camera samples must be distinct and pass liveness", [])
        valid = [(normalize(sample.embedding), sample.jpeg) for sample in samples]
        return self._persist(person, valid, [], len(samples), replace_existing=replace_existing)

    def _persist(self, person: PersonCreate, valid, rejected, images_processed,
                 *, replace_existing=True):
        name, student_code = person.name.strip(), person.student_code
        mean = normalize(np.mean([item[0] for item in valid], axis=0))
        # A generation subdirectory allows a registration to replace an existing library
        # atomically in SQLite, without overwriting files used by the previous generation.
        relative = Path("faces") / student_code / uuid4().hex
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root / "faces"):
            raise ValueError("Invalid Face Library path")
        old_paths = []
        with self.lock:
            target.mkdir(parents=True)
            try:
                for index, (_, encoded) in enumerate(valid, 1):
                    (target / f"{index:02d}.jpg").write_bytes(encoded)
                with self.database.connect() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if not replace_existing and conn.execute(
                        "SELECT 1 FROM persons WHERE student_code=?", (student_code,),
                    ).fetchone():
                        raise DuplicateEnrollment("Mã này đã tồn tại. Hãy dùng mã mới.")
                    now = utc_now()
                    conn.execute(
                        "INSERT INTO persons(student_code,name,created_at,updated_at) "
                        "VALUES(?,?,?,?) "
                        "ON CONFLICT(student_code) DO UPDATE SET name=excluded.name, "
                        "updated_at=excluded.updated_at", (student_code, name, now, now),
                    )
                    person_id = conn.execute("SELECT id FROM persons WHERE student_code=?",
                                             (student_code,)).fetchone()[0]
                    old_paths = [row[0] for row in conn.execute(
                        "SELECT image_path FROM face_embeddings WHERE person_id=? AND image_path "
                        "IS NOT NULL", (person_id,),
                    )]
                    conn.execute("DELETE FROM face_embeddings WHERE person_id=?", (person_id,))
                    for index, (embedding, _) in enumerate(valid, 1):
                        conn.execute(
                            "INSERT INTO face_embeddings(person_id,embedding,image_path,kind,model,"
                            "created_at) VALUES(?,?,?,?,?,?)",
                            (person_id, normalize(embedding).astype("<f4").tobytes(),
                             (relative / f"{index:02d}.jpg").as_posix(), "sample",
                             self.settings.face_model, now),
                        )
                    conn.execute(
                        "INSERT INTO face_embeddings(person_id,embedding,kind,model,created_at) "
                        "VALUES(?,?,?,?,?)", (person_id, mean.astype("<f4").tobytes(), "mean",
                                               self.settings.face_model, now),
                    )
            except Exception:
                shutil.rmtree(target)
                raise
            try:
                self.gallery.refresh()
            finally:
                self.delete_files(old_paths)
        return {"success": True, "person_id": person_id, "name": name,
                "images_processed": images_processed, "valid_faces": len(valid),
                "rejected": rejected}

    def delete_files(self, paths: list[str]) -> None:
        for stored in paths:
            path = (self.root / stored).resolve()
            if not (path.is_relative_to(self.root / "faces")
                    or path.is_relative_to(self.root / "snapshots")):
                raise ValueError("Stored path escapes the data directory")
            path.unlink(missing_ok=True)
            # Only remove an empty generation folder, never recursively delete user input.
            if path.parent != self.root and path.parent.is_dir() and not any(path.parent.iterdir()):
                path.parent.rmdir()

    def delete(self, person_id: int, delete_person: bool = False) -> bool:
        with self.lock:
            with self.database.connect() as conn:
                person = conn.execute("SELECT student_code FROM persons WHERE id=?",
                                      (person_id,)).fetchone()
                if not person:
                    return False
                folder = (self.root / "faces" / person["student_code"]).resolve()
                if folder.parent != self.root / "faces":
                    raise ValueError("Invalid person library directory")
                paths = [row[0] for row in conn.execute(
                    "SELECT image_path FROM face_embeddings WHERE person_id=? "
                    "AND image_path IS NOT NULL", (person_id,),
                )]
                if delete_person:
                    paths.extend(row[0] for row in conn.execute(
                        "SELECT snapshot_path FROM face_events WHERE person_id=? "
                        "AND snapshot_path IS NOT NULL", (person_id,),
                    ))
                    conn.execute("DELETE FROM persons WHERE id=?", (person_id,))
                else:
                    conn.execute("DELETE FROM face_embeddings WHERE person_id=?", (person_id,))
            try:
                self.gallery.refresh()
            finally:
                self.delete_files(paths)
                # Include orphaned generations left by a previously interrupted registration.
                # The resolved target is verified to be exactly one person's child directory.
                if folder.is_dir():
                    shutil.rmtree(folder)
        return True
