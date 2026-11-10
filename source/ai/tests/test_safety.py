from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai.api.app import create_app
from ai.config import Settings
from ai.core.ai_pipeline import AIPipeline
from ai.core.frame_buffer import FramePacket
from ai.core.service import ServiceRuntime
from ai.detection.types import TrackObservation
from ai.safety.monitor import SafetyMonitor
from ai.safety.settings import SafetySettings


def packet(sequence=1, when=10, session=1):
    return FramePacket(sequence, session, when, 1000 + when, np.zeros((100, 200, 3), np.uint8))


@pytest.fixture
def monitor(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path)
    return SafetyMonitor(cfg)


def tracks(ids=(1, 2, 3, 4), offset=0):
    return [
        TrackObservation(i, (50 + j * 4 + offset, 25, 70 + j * 4 + offset, 80), 0.9)
        for j, i in enumerate(ids)
    ]


def test_crowd_requires_continuous_observed_group_and_expires(monitor):
    monitor.crowd(packet(1, 10), tracks())
    for _ in range(10):
        monitor.crowd(packet(1, 25), tracks())
    assert not monitor.result(True, 10)["events"]
    for index in range(1, 11):
        monitor.crowd(packet(index + 1, 10 + index), tracks())
    result = monitor.result(True, 20)
    assert result["events"][0]["kind"] == "crowding"
    assert result["events"][0]["count"] == 4
    assert not {"members", "name", "track_ids"} & result["events"][0].keys()
    assert not monitor.result(False, 20)["events"]
    monitor.crowd(packet(12, 21), [])
    assert monitor.result(True, 21)["events"]
    assert not monitor.result(True, 21)["crowd"]["groups"]
    assert not monitor.result(True, 24)["events"]


def test_crowd_region_dispersed_people_and_replaced_members_do_not_accumulate(monitor):
    monitor.configure(SafetySettings(region={"x": 0.8, "y": 0, "w": 0.2, "h": 1}).model_dump())
    for i in range(12):
        monitor.crowd(packet(i, 10 + i), tracks())
    assert not monitor.result(True, 21)["events"]
    monitor.configure(SafetySettings().model_dump())
    for i in range(12):
        monitor.crowd(packet(i, 10 + i), tracks(tuple(range(i * 4, i * 4 + 4))))
    assert not monitor.result(True, 21)["events"]
    separated = [TrackObservation(i, (i * 60, 20, i * 60 + 10, 80), 0.9) for i in range(4)]
    monitor.crowd(packet(13, 23), separated)
    assert not monitor.groups


def test_fire_confirmation_requires_same_region_and_resets_on_miss_or_session(monitor):
    detection = {
        "kind": "fire",
        "confidence": 0.9,
        "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.3},
    }
    output = [detection]
    monitor.detector = SimpleNamespace(
        detect=lambda frame, config: output, model_id="test", device="cpu"
    )
    monitor.started = True
    for i in range(4):
        monitor.fire(packet(i, 10 + i * 0.5))
    assert not monitor.result(True, 11.5)["events"]
    monitor.fire(packet(4, 12))
    event = monitor.result(True, 12)["events"][0]
    assert event["kind"] == "fire"
    monitor.fire(packet(4, 12.1))
    output.clear()
    monitor.fire(packet(5, 12.5))
    assert monitor.result(True, 12.5)["events"][0]["id"] == event["id"]
    assert not monitor.result(True, 12.5)["fire"]["detections"]
    assert not monitor.result(True, 15)["events"]
    output.append(detection)
    monitor.fire(packet(1, 15.5, session=2))
    assert not monitor.result(True, 15.5)["events"]


def test_fire_and_people_failures_are_independent(monitor):
    monitor.started = True

    def broken(*args):
        raise RuntimeError("test")

    monitor.detector = SimpleNamespace(detect=broken)
    monitor.fire(packet())
    monitor.crowd(packet(), tracks())
    assert monitor.result(True, 10)["fire"]["status"] == "error"
    assert monitor.result(True, 10)["crowd"]["status"] == "running"
    pipeline = AIPipeline(monitor.settings)
    calls = []
    pipeline.safety.fire = lambda frame: calls.append(frame.sequence)
    pipeline.process(packet())  # No person model loaded; fire still gets the source frame.
    assert calls == [1]


def test_config_persists_and_invalid_config_never_activates_defaults(monitor):
    policy = SafetySettings(crowd_min_people=5, fire_enabled=False).model_dump()
    before = monitor.revision
    monitor.configure(policy)
    assert monitor.revision != before
    assert SafetyMonitor(monitor.settings).config.crowd_min_people == 5
    monitor.path.write_text('{"broken": true}')
    restarted = SafetyMonitor(monitor.settings)
    assert restarted.config_error and not restarted.config.fire_enabled
    with pytest.raises(ValidationError):
        monitor.configure(dict(policy, region={"x": 0.9, "w": 0.5}))


def test_policy_api_is_local_room_scoped_and_models_are_not_loaded(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path, enable_face_recognition=False)
    runtime = ServiceRuntime(cfg, start_camera=False, load_models=False)
    app = create_app(cfg, runtime)
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/safety/room1").status_code == 200
        assert client.get("/api/safety/room2").status_code == 409
        body = SafetySettings(crowd_min_people=6).model_dump()
        assert (
            client.put("/api/safety/room1", json=body).json()["settings"]["crowd_min_people"] == 6
        )
        assert client.put("/api/safety/room1", json=dict(body, crowd_seconds=0)).status_code == 422
    with TestClient(
        create_app(cfg, ServiceRuntime(cfg, start_camera=False, load_models=False)),
        client=("192.0.2.1", 50000),
    ) as client:
        assert client.get("/api/safety/room1").status_code == 403
