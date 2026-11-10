"""Portable Windows launcher. Paths are resolved from this file, never the sender's PC."""
import argparse
import getpass
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / "runtime/python/python.exe"
WEB = ROOT / "source/dashboard"
AI = ROOT / "source/ai"
DATA = ROOT / "data"
STATE = DATA / "processes.json"


def environment(mode):
    from dotenv import dotenv_values
    env = dict(os.environ)
    # Never inherit the sender's or another running project's live configuration.
    for key in ("MOCK_MODE", "AUTH_ENABLED", "PI_HOST", "MQTT_HOST", "MQTT_PASSWORD", "RTSP_URL", "DATABASE_PATH", "USERS_FILE", "SESSION_SECRET", "DATA_DIR"):
        env.pop(key, None)
    env.update({k: v for k, v in dotenv_values(ROOT / "config/live.env").items() if v is not None})
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1",
               MOCK_MODE=str(mode == "demo").lower(), AUTH_ENABLED=str(mode != "demo").lower(),
               DATABASE_PATH=str(DATA / ("demo.db" if mode == "demo" else "live.db")),
               USERS_FILE=str(DATA / "users.json"), AI_SERVICE_URL="http://127.0.0.1:8100",
               FFMPEG_PATH=str(ROOT / "runtime/ffmpeg/ffmpeg.exe"),
               SESSION_SECRET=(DATA / "session.key").read_text("utf-8"))
    if mode == "demo":
        env.update(AI_SERVICE_URL="", MQTT_PASSWORD="", ROOM1_RTSP_URL="")
    return env


def init():
    DATA.mkdir(exist_ok=True)
    (DATA / "logs").mkdir(exist_ok=True)
    (DATA / "ultralytics/Ultralytics").mkdir(parents=True, exist_ok=True)
    (DATA / "matplotlib").mkdir(exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(DATA / "ultralytics"))
    os.environ.setdefault("MPLCONFIGDIR", str(DATA / "matplotlib"))
    if not (DATA / "session.key").exists():
        (DATA / "session.key").write_text(secrets.token_urlsafe(48), encoding="utf-8")


def port_available(port):
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def request(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (OSError, TimeoutError):
        return 0


def process_alive(pid):
    import psutil
    try:
        process = psutil.Process(pid)
        return Path(process.exe()).resolve() == PYTHON.resolve() and process.is_running()
    except (psutil.Error, OSError):
        return False


def owned_processes():
    if not STATE.exists():
        return {}
    return json.loads(STATE.read_text("utf-8"))


def stop():
    import psutil
    state = owned_processes()
    for key in ("ai_pid", "web_pid"):
        pid = state.get(key)
        if pid and process_alive(pid):
            process = psutil.Process(pid)
            # Restrict stopping to this extracted copy, never another Python or dashboard.
            if Path(process.cwd()).resolve() in (WEB.resolve(), AI.resolve()):
                process.terminate()
                try:
                    process.wait(timeout=10)
                except psutil.TimeoutExpired:
                    process.kill()
    STATE.unlink(missing_ok=True)
    print("Da dung dich vu cua goi nay.")


def spawn(arguments, cwd, env, name):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = open(DATA / "logs" / f"{name}-{stamp}.log", "ab")
    try:
        process = subprocess.Popen([str(PYTHON), *arguments], cwd=cwd, env=env,
                                   stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        out.close()
    return process


def account():
    env = environment("real")
    subprocess.run([str(PYTHON), "-m", "backend.auth", "add", "admin", "admin"],
                   cwd=WEB, env=env, check=True)


def run(mode, port=None, ai_port=8100, browser=True):
    state = owned_processes()
    if state.get("web_pid") and process_alive(state["web_pid"]):
        if state.get("mode") != mode:
            raise RuntimeError("Goi nay dang chay che do khac. Mo STOP.cmd truoc khi doi che do.")
        url = f"http://127.0.0.1:{state['web_port']}/#dashboard"
        print("Dashboard dang chay:", url)
        if browser:
            os.startfile(url)
        return
    env = environment(mode)
    if mode == "real":
        if not env.get("PI_HOST") or env["PI_HOST"] == "PI_HOST_HERE" or not env.get("MQTT_PASSWORD"):
            raise RuntimeError("Mo config/live.env, dien PI_HOST va MQTT_PASSWORD truoc khi chay thiet bi that.")
        if not (DATA / "users.json").exists():
            print("Tao tai khoan admin rieng cho may nhan (mat khau toi thieu 8 ky tu).")
            account()
        if not port_available(ai_port):
            raise RuntimeError(f"Cong AI {ai_port} dang duoc ung dung khac su dung; khong dung ung dung do.")
    if port is None:
        port = next((p for p in range(8000, 8020) if port_available(p)), None)
    if port is None or not port_available(port):
        raise RuntimeError("Cong web dang ban. Dung --port voi mot cong trong.")
    state = {"mode": mode, "web_port": port, "ai_port": ai_port}
    if mode == "real":
        from dotenv import dotenv_values
        ai_env = dict(env)
        ai_env.update({k: v for k, v in dotenv_values(ROOT / "config/ai.env").items() if v is not None})
        if ai_env.get("CAMERA_MODE") == "rtsp" and not ai_env.get("RTSP_URL", "").startswith(("rtsp://", "rtsps://")):
            raise RuntimeError("Mo config/ai.env va dien RTSP_URL cua camera Pi. Hoac chon CAMERA_MODE=webcam.")
        ai_env.update(AI_HOST="127.0.0.1", AI_PORT=str(ai_port), DEBUG_VIEW="false",
                      DATA_DIR=str(DATA / "ai"), FACE_MODEL_ROOT=str(DATA / "ai"),
                      OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp", YOLO_CONFIG_DIR=str(DATA / "ultralytics"))
        env["AI_SERVICE_URL"] = f"http://127.0.0.1:{ai_port}"
        if ai_env.get("CAMERA_MODE") == "rtsp":
            env["ROOM1_RTSP_URL"] = ai_env["RTSP_URL"]
        state["ai_pid"] = spawn(["-m", "ai.main", "--serve", "--no-debug"], AI, ai_env, "ai").pid
        STATE.write_text(json.dumps(state), encoding="utf-8")
    web = spawn(["-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port),
                 "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"], WEB, env, "web")
    state["web_pid"] = web.pid
    STATE.write_text(json.dumps(state), encoding="utf-8")
    url = f"http://127.0.0.1:{port}"
    for _ in range(90):
        if web.poll() is not None:
            raise RuntimeError("Web chua khoi dong duoc. Xem data/logs/web-*.log.")
        if request(url + "/api/auth/me") == (200 if mode == "demo" else 401):
            break
        time.sleep(1)
    else:
        raise RuntimeError("Web khoi dong qua lau. Xem data/logs/.")
    print("Dashboard:", url + "/#dashboard")
    print("DEMO: du lieu mo phong, khong dieu khien board." if mode == "demo" else "Thiet bi that: can Pi, MQTT va camera da duoc cau hinh.")
    if browser:
        os.startfile(url + "/#dashboard")


def repair_ai():
    subprocess.run([str(PYTHON), "-m", "pip", "install", "--break-system-packages", "--extra-index-url", "https://download.pytorch.org/whl/cpu",
                    "-r", str(ROOT / "requirements-lock.txt")], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["demo", "real", "stop", "account", "repair", "check"], nargs="?", default="demo")
    parser.add_argument("--port", type=int)
    parser.add_argument("--ai-port", type=int, default=8100)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    init()
    if args.action == "stop":
        stop()
    elif args.action == "account":
        account()
    elif args.action == "repair":
        repair_ai()
    elif args.action == "check":
        import cv2, fastapi, insightface, onnxruntime, paho.mqtt.client, torch, ultralytics, uvicorn
        print(json.dumps({"python":sys.version.split()[0], "torch":torch.__version__, "onnx":onnxruntime.__version__, "runtime":"OK"}))
    else:
        run(args.action, args.port, args.ai_port, not args.no_browser)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        print("LOI:", str(error))
        sys.exit(1)
