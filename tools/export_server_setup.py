"""Export device connection settings for a new Windows server; never export user data."""
import argparse
import hashlib
from io import StringIO
import json
from pathlib import Path
import zipfile

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
LIVE_KEYS = {
    'PI_HOST', 'MQTT_HOST', 'MQTT_PORT', 'MQTT_USERNAME', 'MQTT_PASSWORD', 'MQTT_TLS',
    'ROOM1_RTSP_URL', 'ROOM2_RTSP_URL', 'ROOM1_WEBRTC_URL', 'ROOM2_WEBRTC_URL',
    'AI_LIVENESS_MIN_SCORE', 'COMMAND_TIMEOUT_SECONDS', 'HISTORY_INTERVAL_SECONDS',
    'HISTORY_RETENTION_DAYS', 'EVENT_RETENTION_DAYS',
}
LOCAL_AI_KEYS = {'DATA_DIR', 'FACE_MODEL_ROOT', 'AI_HOST', 'AI_PORT', 'DEVICE',
                 'YOLO_MODEL', 'DEBUG_VIEW', 'CORS_ORIGINS'}


def env_text(values):
    # Use dotenv's quoted-string escaping, preserving passwords containing quotes/backslashes.
    lines = []
    for key, value in values.items():
        value = str(value)
        if '\n' in value or '\r' in value or '\x00' in value or '${' in value:
            raise ValueError('A configuration value cannot be transferred safely.')
        escaped = value.replace('\\', '\\\\').replace("'", "\\'")
        lines.append("%s='%s'" % (key, escaped))
    text = '\n'.join(lines) + '\n'
    if dict(dotenv_values(stream=StringIO(text), interpolate=False)) != dict(values):
        raise ValueError('Configuration did not pass the round-trip check.')
    return text.encode('utf-8')


def export_setup(dashboard_env, ai_env, destination):
    destination = Path(destination)
    if destination.exists():
        raise ValueError('Output already exists; choose a new file to preserve the previous package.')
    live_source = dotenv_values(dashboard_env)
    ai_source = dotenv_values(ai_env)
    live = {key: value for key, value in live_source.items() if key in LIVE_KEYS and value is not None}
    live['PI_HOST'] = live_source.get('PI_HOST') or live_source.get('MQTT_HOST') or ''
    if not live['PI_HOST'] or not live.get('MQTT_PASSWORD'):
        raise ValueError('The source server needs a Pi address and MQTT password.')
    live['MQTT_CLIENT_ID'] = ''  # Each server gets its own connection ID.
    ai_defaults = dotenv_values(ROOT / 'config/ai.env.example', interpolate=False)
    ai = {key: ai_source.get(key, default) for key, default in ai_defaults.items()
          if key not in LOCAL_AI_KEYS and ai_source.get(key, default) is not None}
    ai.update(CAMERA_MODE='rtsp', DEVICE='cpu', YOLO_MODEL='yolo11n.pt', DEBUG_VIEW='false',
              AI_HOST='127.0.0.1', AI_PORT='8100', DATA_DIR='ai/data', FACE_MODEL_ROOT='')
    if not ai.get('RTSP_URL', '').startswith(('rtsp://', 'rtsps://')):
        raise ValueError('The source server needs a Pi RTSP camera URL.')
    live.setdefault('ROOM1_RTSP_URL', ai['RTSP_URL'])
    # A local HTTP dashboard needs the Pi player as a fallback before MQTT camera metadata arrives.
    if not live.get('ROOM1_WEBRTC_URL'):
        from urllib.parse import urlsplit
        stream_path = urlsplit(ai['RTSP_URL']).path.strip('/')
        host = live['PI_HOST']
        if ':' in host:
            host = '[' + host + ']'
        live['ROOM1_WEBRTC_URL'] = 'http://%s:8889/%s/' % (host, stream_path)
    entries = {'config/live.env': env_text(live), 'config/ai.env': env_text(ai)}
    manifest = {'application': 'smart-classroom-server-setup', 'version': 1,
                'files': {name: hashlib.sha256(value).hexdigest() for name, value in entries.items()}}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('server-setup.json', json.dumps(manifest))
        for name, value in entries.items():
            archive.writestr(name, value)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dashboard-env', required=True, type=Path)
    parser.add_argument('--ai-env', required=True, type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'data/server-transfer/server-setup.zip')
    args = parser.parse_args()
    try:
        path = export_setup(args.dashboard_env, args.ai_env, args.output)
        print('Private server setup package:', path)
        print('Contains device passwords. Transfer privately; do not upload to GitHub.')
    except (ValueError, OSError, zipfile.BadZipFile):
        raise SystemExit('Cannot export setup. Check source files/settings and choose an unused output path.')
