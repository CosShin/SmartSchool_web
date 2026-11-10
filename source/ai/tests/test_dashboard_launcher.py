from types import SimpleNamespace

from scripts.dashboard_demo import ffmpeg_arguments, write_mediamtx_config


def arguments(**overrides):
    return SimpleNamespace(**{
        "test_pattern": False, "width": 1280, "height": 720, "fps": 30,
        "port": 8100, "rtsp_port": 8554, "webrtc_port": 8889, "ice_port": 8189,
        "stream": "classroom1", **overrides,
    })


def test_one_webcam_publisher_encodes_browser_compatible_video_without_audio():
    command = ffmpeg_arguments("ffmpeg", arguments(), "Webcam name", "rtsp://127.0.0.1:8554/test")
    assert command.count("-i") == 1
    assert command[command.index("-i") + 1] == "video=Webcam name"
    assert command[command.index("-profile:v") + 1] == "baseline"
    assert command[command.index("-bf") + 1] == "0"
    assert "-an" in command


def test_demo_binds_media_to_loopback_and_disables_recording(tmp_path):
    path = tmp_path / "mediamtx.yml"
    write_mediamtx_config(path, arguments())
    config = path.read_text(encoding="utf-8")
    assert "127.0.0.1:8554" in config and "127.0.0.1:8889" in config
    assert "record: false" in config
    assert "0.0.0.0" not in config


def test_existing_dashboard_origins_are_explicitly_allowed(tmp_path):
    path = tmp_path / "mediamtx.yml"
    write_mediamtx_config(path, arguments(software_path="../SoftWare", web_port=3002))
    config = path.read_text(encoding="utf-8")
    assert '"http://localhost:3002"' in config
    assert '"http://127.0.0.1:3002"' in config
    assert '"*"' not in config
