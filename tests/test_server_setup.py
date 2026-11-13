"""Portable server handover without copying accounts, local paths or face databases."""
import importlib.util
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

from dotenv import dotenv_values
import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('export_server_setup', ROOT/'tools/export_server_setup.py')
exporter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(exporter)
POWERSHELL = shutil.which('powershell.exe')


def package(tmp_path):
    source = tmp_path/'sender'
    source.mkdir()
    password = "example-'\\#-password"
    live = {'PI_HOST':'100.100.100.1', 'MQTT_PASSWORD':password,
            'MQTT_USERNAME':'example-user', 'MQTT_CLIENT_ID':'sender-unique-id',
            'SESSION_SECRET':'private-session-not-to-copy', 'AUTH_ENABLED':'false',
            'DATABASE_PATH':'C:/sender/private.db', 'FFMPEG_PATH':'C:/sender/ffmpeg.exe'}
    ai = {'CAMERA_MODE':'rtsp','RTSP_URL':'rtsp://example:fake@100.100.100.1:8554/classroom1',
          'DEVICE':'cuda', 'DATA_DIR':'C:/sender/ai', 'YOLO_MODEL':'C:/sender/model.pt',
          'FACE_LIVENESS_THRESHOLD':'0.88', 'FACE_MODEL_ROOT':'C:/sender/cache'}
    (source/'live.env').write_bytes(exporter.env_text(live))
    (source/'ai.env').write_bytes(exporter.env_text(ai))
    destination = tmp_path/'server-setup.zip'
    exporter.export_setup(source/'live.env', source/'ai.env', destination)
    return destination, password


def read_env(archive, name):
    return dotenv_values(stream=StringIO(archive.read(name).decode('utf-8')), interpolate=False)


def test_export_preserves_connections_and_liveness_but_resets_machine_specific_values(tmp_path):
    path, password = package(tmp_path)
    with zipfile.ZipFile(path) as archive:
        assert set(archive.namelist()) == {'server-setup.json','config/live.env','config/ai.env'}
        live = read_env(archive,'config/live.env')
        ai = read_env(archive,'config/ai.env')
        assert live['MQTT_PASSWORD'] == password
        assert live['MQTT_CLIENT_ID'] == ''
        assert live['PI_HOST'] == '100.100.100.1'
        assert live['ROOM1_RTSP_URL'] == ai['RTSP_URL']
        assert live['ROOM1_WEBRTC_URL'] == 'http://100.100.100.1:8889/classroom1/'
        assert ai['FACE_LIVENESS_THRESHOLD'] == '0.88'
        assert ai['DEVICE'] == 'cpu' and ai['YOLO_MODEL'] == 'yolo11n.pt'
        assert ai['AI_HOST'] == '127.0.0.1' and ai['DATA_DIR'] == 'ai/data'
        assert ai['FACE_MODEL_ROOT'] == ''
        assert not {'SESSION_SECRET','AUTH_ENABLED','DATABASE_PATH','FFMPEG_PATH'} & live.keys()
        assert b'C:/sender' not in b''.join(archive.read(n) for n in archive.namelist())


def test_export_refuses_to_overwrite_existing_private_package(tmp_path):
    destination, _ = package(tmp_path)
    original = destination.read_bytes()
    with pytest.raises(ValueError):
        exporter.export_setup(tmp_path/'sender/live.env', tmp_path/'sender/ai.env', destination)
    assert destination.read_bytes() == original


@pytest.mark.parametrize('value', ['bad\nvalue', 'bad\rvalue', 'bad\x00value', '${SHOULD_NOT_EXPAND}'])
def test_rejects_ambiguous_env_values(value):
    with pytest.raises(ValueError):
        exporter.env_text({'MQTT_PASSWORD':value})


def run_import(receiver, path, import_only=True):
    shutil.copy2(ROOT/'import-server-setup.ps1', receiver/'import-server-setup.ps1')
    arguments = [POWERSHELL,'-NoProfile','-ExecutionPolicy','Bypass','-File',
                 str(receiver/'import-server-setup.ps1'),'-Archive',str(path)]
    if import_only:
        arguments.append('-ImportOnly')
    return subprocess.run(arguments,
                          cwd=receiver, capture_output=True, text=True, timeout=30)


@pytest.mark.skipif(not POWERSHELL, reason='Windows importer')
def test_import_without_python_preserves_existing_accounts_and_backs_up_settings(tmp_path):
    path, password = package(tmp_path)
    receiver = tmp_path/'receiver'
    (receiver/'config').mkdir(parents=True)
    (receiver/'config/live.env').write_text('old-private-settings',encoding='utf-8')
    (receiver/'data').mkdir()
    (receiver/'data/users.json').write_text('existing-accounts',encoding='utf-8')
    result = run_import(receiver, path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert dotenv_values(receiver/'config/live.env')['MQTT_PASSWORD'] == password
    assert password not in result.stdout + result.stderr
    assert (receiver/'data/users.json').read_text() == 'existing-accounts'
    assert [p.read_text() for p in (receiver/'data/setup-backups').glob('*/live.env')] == ['old-private-settings']
    assert not (receiver/'runtime').exists()


@pytest.mark.skipif(not POWERSHELL, reason='Windows importer')
def test_setup_stops_this_copy_then_starts_real_server_after_import(tmp_path):
    path, _ = package(tmp_path)
    receiver = tmp_path/'receiver'
    receiver.mkdir()
    (receiver/'bootstrap.ps1').write_text('''param([string]$Action)
Add-Content -LiteralPath (Join-Path $PSScriptRoot 'steps.txt') -Value $Action
if ($Action -eq 'real' -and -not (Test-Path (Join-Path $PSScriptRoot 'config/live.env'))) { exit 7 }
exit 0
''',encoding='utf-8')
    result = run_import(receiver,path,import_only=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (receiver/'steps.txt').read_text().splitlines() == ['stop','real']


@pytest.mark.skipif(not POWERSHELL, reason='Windows importer')
@pytest.mark.parametrize('corruption', ['outside-path','hash-mismatch','duplicate','wrong-version'])
def test_invalid_package_cannot_write_settings_or_escape_destination(tmp_path,corruption):
    path, _ = package(tmp_path)
    with zipfile.ZipFile(path) as archive:
        items = [(name,archive.read(name)) for name in archive.namelist()]
    if corruption == 'outside-path':
        items[1] = ('../outside.env',items[1][1])
    elif corruption == 'hash-mismatch':
        items[1] = (items[1][0],b'MQTT_PASSWORD=changed\n')
    elif corruption == 'duplicate':
        items[2] = items[1]
    else:
        manifest = json.loads(items[0][1])
        manifest['version'] = 999
        items[0] = (items[0][0],json.dumps(manifest).encode())
    bad = tmp_path/'bad.zip'
    with zipfile.ZipFile(bad,'w') as archive:
        for name,content in items:
            archive.writestr(name,content)
    receiver = tmp_path/'receiver'
    receiver.mkdir()
    result = run_import(receiver,bad)
    assert result.returncode == 1
    assert not (receiver/'config').exists()
    assert not (tmp_path/'outside.env').exists()
