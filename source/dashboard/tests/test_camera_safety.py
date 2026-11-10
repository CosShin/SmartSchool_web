import copy
import time

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend import config, database
from backend.routes_safety import router
from backend.safety_models import SafetySettings
from backend.services import safety_service as service
from backend.services import room_service


def result(kind="fire", **changes):
    now = time.time()
    event = dict(id="a"*32, kind=kind, bbox=dict(x=.1,y=.1,w=.2,h=.3), started_at=now-12, observed_at=now-.1,
                 confidence=.9, count=4)
    event.update(changes)
    return dict(room_id="room1", frame_timestamp=now-.1, metadata_age_seconds=.1, camera={"online":True},
                safety=dict(version=1, room_id="room1", settings=SafetySettings().model_dump(),
                            fire=dict(status="running", model=service.MODEL, sampled_at=now-.1, detections=[]),
                            crowd=dict(status="running", sampled_at=now-.1, groups=[]), events=[event]))


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path/'safety.db')
    database.initialize()
    return database


@pytest.mark.parametrize("kind", ["fire", "smoke", "crowding"])
def test_valid_evidence_creates_one_persistent_alert_and_survives_repoll_and_resolution(db, kind):
    public = service.public_state(result(kind))
    assert public['events']
    for _ in range(3):
        service.record('room1', public)
    with db.connect() as conn:
        rows = conn.execute('SELECT * FROM alerts').fetchall()
        assert len(rows) == 1 and rows[0]['source'] == 'camera_ai'
        conn.execute("UPDATE alerts SET status='resolved'")
    service.record('room1', public)
    # New episode in the cooldown does not create an alert storm.
    public['events'][0]['id'] = 'b'*32
    service.record('room1', public)
    with db.connect() as conn:
        assert conn.execute('SELECT COUNT(*) FROM alerts').fetchone()[0] == 1
    db.initialize()  # Idempotent migration preserves alerts.


@pytest.mark.parametrize("mutation", [
    lambda r:r['camera'].update(online=False),
    lambda r:r.update(metadata_age_seconds=10),
    lambda r:r.update(frame_timestamp=time.time()+1),
    lambda r:r['safety']['fire'].update(model='unknown'),
    lambda r:r['safety']['fire'].update(status='error'),
    lambda r:r['safety']['settings'].update(fire_enabled=False),
    lambda r:r['safety']['events'][0].update(confidence=float('nan')),
    lambda r:r['safety']['events'][0].update(observed_at=time.time()+1),
    lambda r:r['safety']['events'][0].update(started_at=time.time()-.2),
    lambda r:r['safety']['events'][0].update(bbox=dict(x=.9,y=0,w=.5,h=.1)),
    lambda r:r['safety'].update(room_id='room2'),
])
def test_invalid_stale_disabled_or_cross_room_evidence_cannot_create_alert(db, mutation):
    payload=result();mutation(payload)
    public=service.public_state(payload)
    assert not public['events']
    service.record('room1',public)
    with db.connect() as conn:
        assert not conn.execute('SELECT * FROM alerts').fetchall()


def test_overlay_is_actor_free_and_does_not_inherit_arbitrary_fields():
    payload=result()
    payload['safety']['events'][0].update(name='Private',embedding=[1,2],person_id=1)
    public=service.public_state(payload)
    assert not {'name','embedding','person_id'} & public['events'][0].keys()
    assert service.public_state(None)['fire']['status']=='offline'
    payload.pop('safety')
    assert not service.public_state(payload)['events']


def test_policy_proxy_requires_admin_for_changes_and_never_calls_real_ai(monkeypatch):
    app=FastAPI(); user={'role':'viewer','username':'test'};calls=[]
    @app.middleware('http')
    async def identity(request:Request,call_next):
        request.state.user=user
        return await call_next(request)
    app.include_router(router)
    monkeypatch.setattr(config,'MOCK_MODE',False)
    monkeypatch.setattr(room_service,'get_room',lambda key:{} if key=='room1' else None)
    monkeypatch.setattr(room_service,'record_event',lambda *a,**kw:None)
    def exchange(room,policy=None):
        calls.append((room,policy))
        return {'room_id':room,'settings':(policy or SafetySettings()).model_dump()}
    monkeypatch.setattr(service,'exchange',exchange)
    with TestClient(app) as client:
        assert client.get('/api/rooms/room1/safety').status_code==200
        body=SafetySettings().model_dump()
        assert client.put('/api/rooms/room1/safety',json=body).status_code==403
        user['role']='admin'
        assert client.put('/api/rooms/room1/safety',json=body).status_code==200
        assert client.put('/api/rooms/room1/safety',json=dict(body,crowd_seconds=0)).status_code==422
        assert client.get('/api/rooms/room2/safety').status_code==404
        monkeypatch.setattr(config,'MOCK_MODE',True)
        assert client.put('/api/rooms/room1/safety',json=body).status_code==503
    assert len(calls)==2
