"""Public launch metadata must not expose live data or remove API authentication."""
from fastapi.testclient import TestClient
from backend import config
from backend.main import app


def test_customer_metadata_is_public_but_data_and_camera_stay_private(monkeypatch):
    monkeypatch.setattr(config,'AUTH_ENABLED',True)
    monkeypatch.setattr(config,'MOCK_MODE',False)
    # No lifespan: no MQTT/AI/camera connections and no live database access.
    client=TestClient(app)
    response=client.get('/api/client-info')
    assert response.status_code==200
    assert response.json()==dict(application='smart-classroom',version=1,mode='live',auth_required=True)
    for path in ('/api/rooms','/api/rooms/room1/camera','/api/rooms/room1/camera/stream','/api/settings'):
        assert client.get(path).status_code==401
    assert client.post('/api/rooms/room1/control',json={'relay1':True}).status_code==401


def test_mock_server_identifies_itself_for_customer_rejection(monkeypatch):
    monkeypatch.setattr(config,'MOCK_MODE',True)
    assert TestClient(app).get('/api/client-info').json()['mode']=='demo'
