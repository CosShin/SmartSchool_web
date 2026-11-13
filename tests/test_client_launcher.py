"""Exercise the customer entry point without Python/runtime/config or any real devices."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import socket
import subprocess
import threading

import pytest

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which('powershell.exe')
pytestmark = pytest.mark.skipif(not POWERSHELL, reason='Windows PowerShell entry point')


@contextmanager
def central_server(**changes):
    metadata = dict(application='smart-classroom', version=1, mode='live', auth_required=True)
    metadata.update(changes)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/api/client-info':
                self.send_error(404)
                return
            payload = json.dumps(metadata).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *_):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield 'http://127.0.0.1:' + str(server.server_port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def run_client(tmp_path, url, action='client'):
    shutil.copy2(ROOT/'bootstrap.ps1', tmp_path/'bootstrap.ps1')
    (tmp_path/'client-config.json').write_text(json.dumps({'server_url':url}), encoding='utf-8')
    # No runtime-manifest, Python, local API, .env or credentials are supplied.
    result = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                             str(tmp_path/'bootstrap.ps1'), '-Action', action, '-NoBrowser'],
                            cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert not (tmp_path/'runtime').exists()
    assert not (tmp_path/'config').exists()
    assert not (tmp_path/'.cache').exists()
    return result


def test_customer_connects_without_any_local_installation(tmp_path):
    with central_server() as url:
        result = run_client(tmp_path, url)
    assert result.returncode == 0, result.stdout + result.stderr
    assert url + '/#dashboard' in result.stdout


@pytest.mark.parametrize('metadata,message', [
    ({'mode':'demo'}, 'DEMO'),
    ({'auth_required':False}, 'AUTH_ENABLED'),
    ({'application':'another-app'}, 'khong phai'),
    ({'version':2}, 'khong phai'),
])
def test_customer_never_falls_back_to_demo_or_unprotected_server(tmp_path, metadata, message):
    with central_server(**metadata) as url:
        result = run_client(tmp_path, url)
    assert result.returncode == 1
    assert message in result.stdout


def test_offline_central_server_does_not_start_a_fake_local_server(tmp_path):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    result=run_client(tmp_path,'http://127.0.0.1:'+str(port))
    assert result.returncode == 1
    assert 'chua truy cap duoc' in result.stdout
    assert not (tmp_path/'data').exists()


@pytest.mark.parametrize('url', ['http://example.com', 'https://user:password@example.com', 'file:///C:/Windows'])
def test_rejects_remote_http_and_credentials_in_link(tmp_path,url):
    result=run_client(tmp_path,url)
    assert result.returncode==1
    assert 'Dia chi may chu khong hop le' in result.stdout


def test_client_does_not_stop_a_real_server_on_the_same_pc(tmp_path):
    (tmp_path/'data').mkdir()
    state={'mode':'real','web_pid':1234,'ai_pid':5678}
    (tmp_path/'data/processes.json').write_text(json.dumps(state),encoding='utf-8')
    with central_server() as url:
        result=run_client(tmp_path,url)
    assert result.returncode==0,result.stdout+result.stderr
    assert json.loads((tmp_path/'data/processes.json').read_text('utf-8'))==state


def test_normal_and_legacy_customer_buttons_use_client_mode():
    assert '-Action client' in (ROOT/'START.cmd').read_text('utf-8')
    assert '-Action client' in (ROOT/'START_REAL.cmd').read_text('utf-8')
    assert '-Action demo' in (ROOT/'START_DEMO.cmd').read_text('utf-8')
    assert '-Action real' in (ROOT/'START_SERVER.cmd').read_text('utf-8')
