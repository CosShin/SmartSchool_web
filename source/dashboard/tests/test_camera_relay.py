"""Camera access checks use fake frames, never real cameras or actuators."""
import asyncio
import io
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend import auth, config, main
from backend.services import camera_relay as relay


def test_jpeg_split_handles_noise_and_partial_markers():
    class Chunks:
        def __init__(self):
            self.parts = iter([b"noise\xff", b"\xd8first\xff", b"\xd9\xff\xd8second\xff\xd9", b""])
        def read(self, _):
            return next(self.parts)
    assert list(relay.jpeg_frames(Chunks())) == [b"\xff\xd8first\xff\xd9", b"\xff\xd8second\xff\xd9"]


def test_parser_rejects_unbounded_frame():
    with pytest.raises(ValueError):
        list(relay.jpeg_frames(io.BytesIO(b"\xff\xd8" + b"x" * 2_010_000)))


def test_stale_frame_is_not_shown():
    stream = relay.Relay("room1")
    stream.frame, stream.captured = b"jpeg", time.monotonic()
    assert stream.latest()[1] == b"jpeg"
    stream.captured -= relay.FRAME_TTL + 1
    assert stream.latest()[1] is None


def test_viewer_limit_does_not_spawn_another_reader(monkeypatch):
    stream = relay.Relay("room1")
    stream.viewers = relay.MAX_VIEWERS
    monkeypatch.setattr(stream, "run", lambda: pytest.fail("must not start camera"))
    with pytest.raises(HTTPException) as error:
        stream.acquire()
    assert error.value.status_code == 429
    assert stream.viewers == relay.MAX_VIEWERS


def test_camera_is_guarded_and_viewer_can_only_read(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AUTH_ENABLED", True)
    monkeypatch.setattr(config, "USERS_FILE", tmp_path / "users.json")
    auth.save_users({"test_viewer": {"role": "viewer", "rooms": [], "password": auth.hash_password("test-only-password")}})
    monkeypatch.setattr(main, "require_room", lambda _: {"id": "room1"})
    stream = relay.Relay("room1")
    stream.viewers = 1
    stream.frame, stream.captured = b"\xff\xd8fake\xff\xd9", time.monotonic()
    async def fake_open(_):
        return stream
    async def one_frame(*args):
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n\xff\xd8fake\xff\xd9\r\n"
    monkeypatch.setattr(relay, "open_preview", fake_open)
    monkeypatch.setattr(relay, "preview", one_frame)
    # No lifespan: avoid MQTT, SQLite initialization and background tasks.
    client = TestClient(main.app)
    path = "/api/rooms/room1/camera/stream"
    assert client.get(path).status_code == 401
    assert client.post("/api/auth/login", json={"username": "test_viewer", "password": "test-only-password"}).status_code == 200
    assert client.get(path).status_code == 200
    assert client.post("/api/rooms/room1/control", json={"relay1": True}).status_code == 403
    client.post("/api/auth/logout")
    assert client.get(path).status_code == 401


def test_revoked_session_stops_stream_and_releases_reader():
    stream = relay.Relay("room1")
    stream.viewers = 1
    class Request:
        async def is_disconnected(self):
            return False
    async def check():
        assert [part async for part in relay.preview(stream, Request(), lambda: False)] == []
    asyncio.run(check())
    assert stream.viewers == 0


def test_https_cookie_is_secure(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AUTH_ENABLED", True)
    monkeypatch.setattr(config, "USERS_FILE", tmp_path / "users.json")
    auth.save_users({"viewer": {"role": "viewer", "password": auth.hash_password("test-only-password")}})
    client = TestClient(main.app, base_url="https://testserver")
    response = client.post("/api/auth/login", json={"username": "viewer", "password": "test-only-password"})
    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]
