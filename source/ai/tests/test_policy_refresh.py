from ai.config import Settings
from ai.core.service import ServiceRuntime
from ai.safety.settings import SafetySettings


def test_policy_change_replaces_cached_worker_metadata_without_another_frame(tmp_path):
    cfg = Settings(_env_file=None, data_dir=tmp_path, enable_face_recognition=False)
    runtime = ServiceRuntime(cfg, start_camera=False, load_models=False).start()
    try:
        # Use the already-published startup snapshot; no camera/thread is started.
        runtime.start_camera = True
        assert runtime.results()["safety"]["settings"]["crowd_min_people"] == 4
        policy = SafetySettings(crowd_min_people=6, fire_enabled=False)
        runtime.worker.pipeline.safety.configure(policy.model_dump())
        state = runtime.results()["safety"]
        assert state["settings"]["crowd_min_people"] == 6
        assert state["fire"]["status"] == "disabled"
    finally:
        runtime.stop()
