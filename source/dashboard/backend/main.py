import asyncio
import csv
import io
import json
import logging
import time
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from . import auth, config, database
from .routes_faces import router as face_enrollment_router
from .routes_safety import router as safety_router
from .models import ControlCommand, LoginRequest, ModeCommand, SpeakerCommand, Settings
from .mqtt_client import bridge
from .services import room_service, alert_service, camera_service, camera_relay, ai_service, smoke_alarm
from .websocket_manager import manager


def system_status():
    pi = bridge.gateway_online()
    network = bridge.gateway.get("network") or {}

    def state(ok):
        return "online" if config.MOCK_MODE or ok else "offline"
    return {"mock_mode": config.MOCK_MODE, "services": {
        # The uplink (4G) is reported by the Pi; LAN monitoring keeps working without it.
        "4g": state(pi and network.get("internet_available") is True),
        "mqtt": state(bridge.connected),
        "raspberry": state(pi),
        "ai": "online" if config.MOCK_MODE else ai_service.status,
        "camera": state(any(r["camera_online"] for r in room_service.states.values()))},
        "updated_at": datetime.now(timezone.utc).isoformat()}


def snapshot():
    return {"type": "snapshot", "rooms": room_service.list_rooms(), "alerts": alert_service.list_alerts(),
            "system": system_status()}


async def realtime_loop():
    last_tick = last_cleanup = float("-inf")
    while True:
        try:
            now = time.monotonic()
            if now - last_tick >= config.UPDATE_INTERVAL:
                last_tick = now
                if config.MOCK_MODE:
                    room_service.simulate()
                else:
                    bridge.check_online()
                    if config.AI_SERVICE_URL:
                        try:
                            result = await asyncio.get_running_loop().run_in_executor(None, ai_service.fetch)
                        except (OSError, ValueError):
                            result = None
                        ai_service.apply(result)
                if now - last_cleanup >= 3600:
                    last_cleanup = now
                    room_service.cleanup()
                bridge.dirty = True
            smoke_alarm.tick()
            # A relay/mode change from the board (button, AUTO) is pushed at once, not at the next tick.
            if bridge.dirty:
                bridge.dirty = False
                await manager.broadcast(snapshot())
        except Exception:
            logging.exception("Realtime update failed")
        await asyncio.sleep(0.2)


@asynccontextmanager
async def lifespan(app):
    database.initialize()
    room_service.initialize()
    if config.MOCK_MODE:
        for room_id in room_service.states:
            ai_service.record_faces(room_id, [{"name":"Nguyễn Văn An", "confidence":.98},
                {"name":"Trần Bảo Ngọc", "confidence":.96}, {"name":"Lê Minh Châu", "confidence":.95}])
    bridge.start(asyncio.get_running_loop())
    task = asyncio.create_task(realtime_loop())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    bridge.stop()
    camera_relay.stop_all()


app = FastAPI(title="TTL Smart Classroom", version="1.0.0", lifespan=lifespan)
app.include_router(face_enrollment_router)
app.include_router(safety_router)


PUBLIC_API = {"/api/auth/login", "/api/auth/logout", "/api/client-info"}


@app.middleware("http")
async def revalidate(request, call_next):
    # Every data and control API needs a signed-in user; the static pages themselves hold no data.
    if request.url.path.startswith("/api/") and request.url.path not in PUBLIC_API:
        user = auth.session_user(request.cookies.get(auth.COOKIE))
        if user is None:
            return JSONResponse({"detail": "Cần đăng nhập"}, status_code=401, headers={"Cache-Control": "no-store"})
        request.state.user = user
    response = await call_next(request)
    # Unversioned ES modules: without this, browsers reuse stale JS for hours after an update (ETag keeps it cheap).
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


def require_room(room_id):
    room = room_service.get_room(room_id)
    if not room:
        raise HTTPException(404, "Không tìm thấy phòng học")
    return room


def require_control(request, room_id):
    if not auth.can_control(request.state.user, room_id):
        raise HTTPException(403, "Tài khoản này không có quyền điều khiển phòng này")


@app.post("/api/auth/login")
async def login(credentials: LoginRequest, response: Response, request: Request):
    user = auth.authenticate(credentials.username, credentials.password)
    if user is None:
        await asyncio.sleep(1)  # slows password guessing
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    response.set_cookie(auth.COOKIE, auth.issue(user["username"]), max_age=config.SESSION_HOURS * 3600,
                        httponly=True, secure=request.url.scheme == "https", samesite="strict", path="/")
    return user


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"success": True}


@app.get("/api/auth/me")
def me(request: Request):
    return dict(request.state.user, auth_enabled=config.AUTH_ENABLED)


@app.get("/api/client-info")
def client_info():
    """Connection metadata only; sensor readings, camera and controls still require login."""
    return {"application": "smart-classroom", "version": 1,
            "mode": "demo" if config.MOCK_MODE else "live", "auth_required": config.AUTH_ENABLED}


@app.get("/api/rooms")
def rooms():
    return room_service.list_rooms()


@app.get("/api/rooms/{room_id}")
def room(room_id: str):
    return require_room(room_id)


@app.get("/api/rooms/{room_id}/history")
def history(room_id: str, range: Literal["1h","today","7d","30d"] = "today",
            date: Optional[str] = None, page: int = Query(1,ge=1), limit: int = Query(10,ge=1,le=100),
            sensor: Literal["all","temperature","humidity","light","noise","smoke"] = "all",
            export: bool = False):
    require_room(room_id)
    end = datetime.now(timezone.utc)
    if date:
        try:
            # Filter dates in the user's local timezone (Vietnam, UTC+7).
            day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone(timedelta(hours=7)))
        except ValueError:
            raise HTTPException(422, "Ngày không hợp lệ")
        end = min(end, (day + timedelta(days=1)).astimezone(timezone.utc))
        start = day.astimezone(timezone.utc)
    else:
        local = end.astimezone(timezone(timedelta(hours=7)))
        start = local.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    if range != "today":
        start = end - timedelta(hours={"1h":1,"7d":168,"30d":720}[range])
    with database.connect() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM sensor_data WHERE room_id=? AND created_at>=? AND created_at<=? ORDER BY created_at DESC", (room_id,start.isoformat(),end.isoformat()))]
    if export:
        stream = io.StringIO()
        writer = csv.writer(stream)
        columns = ["created_at","room_id"] + ([sensor] if sensor != "all" else ["temperature","humidity","light","noise","smoke"])
        writer.writerow(columns)
        writer.writerows([[r[k] for k in columns] for r in rows])
        return StreamingResponse(iter(["\ufeff"+stream.getvalue()]), media_type="text/csv; charset=utf-8",
                                 headers={"Content-Disposition": 'attachment; filename="smart-classroom-history.csv"'})
    summary = {}
    for key in ("temperature","humidity","light","noise","smoke"):
        values = [r[key] for r in rows if r[key] is not None]
        summary[key] = {"min":min(values),"max":max(values),"avg":round(sum(values)/len(values),1)} if values else None
    # Average into at most 120 equal time buckets so the chart shows the trend; picking every
    # Nth sample aliased short sensor swings into a sawtooth. Each point keeps its last timestamp.
    span = max((end - start).total_seconds(), 1)
    groups = {}
    for row in reversed(rows):
        offset = (datetime.fromisoformat(row["created_at"]) - start).total_seconds()
        groups.setdefault(min(119, int(offset / span * 120)), []).append(row)
    chart = []
    for group in groups.values():
        point = dict(group[-1])
        for key in ("temperature","humidity","light","noise","smoke"):
            values = [r[key] for r in group if r[key] is not None]
            point[key] = round(sum(values)/len(values),1) if values else None
        chart.append(point)
    return {"records":rows[(page-1)*limit:page*limit], "total":len(rows), "page":page,
            "limit":limit,"summary":summary,"chart":chart}


@app.get("/api/alerts")
def alerts():
    return alert_service.list_alerts()


@app.post("/api/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: int, request: Request):
    if request.state.user["role"] == "viewer":
        raise HTTPException(403, "Tài khoản chỉ xem không thể xác nhận cảnh báo")
    if not alert_service.resolve(alert_id):
        raise HTTPException(404, "Không tìm thấy cảnh báo")
    await manager.broadcast(snapshot())
    return {"success": True}


BOARD_ERRORS = {"board_not_ready": "board chưa sẵn sàng", "speaker_unavailable": "loa trên board không khả dụng",
                "unknown_field": "firmware hiện tại chưa hỗ trợ lệnh này"}
STALE_NOTE = " Màn hình đang hiện trạng thái mới nhất ESP32 đã báo."


async def board_command(request, room_id, payload):
    """Send one control to the ESP32 and wait for its confirmation. Errors say exactly what is known; never resent."""
    result = await bridge.command(room_id, payload)
    status, ack = result["status"], result["ack"] or {}
    error = str(ack.get("error") or "") or None
    room_service.record_event(room_id, "command_result", "dashboard", command_id=result["command_id"], command=payload,
                              status=status, error=error, user=request.state.user["username"])
    if status == "confirmed":
        return result
    if status == "offline":
        raise HTTPException(503, "Mất kết nối MQTT tới Raspberry Pi, lệnh chưa được gửi.")
    if error == "mqtt_disconnected":
        raise HTTPException(503, "Mất kết nối MQTT trong lúc chờ ESP32 xác nhận." + STALE_NOTE)
    if status == "rejected":
        raise HTTPException(502, "ESP32 từ chối lệnh: " + BOARD_ERRORS.get(error, error or "không rõ lý do"))
    if status == "timeout":
        raise HTTPException(504, "ESP32 không phản hồi trong %g giây (không có ACK)." % config.COMMAND_TIMEOUT + STALE_NOTE)
    raise HTTPException(504, "ESP32 đã nhận lệnh nhưng chưa báo trạng thái mới trong %g giây." % config.COMMAND_TIMEOUT + STALE_NOTE)


def require_online(room):
    if not room["online"]:
        raise HTTPException(503, "ESP32 đang ngoại tuyến")


@app.post("/api/rooms/{room_id}/mode")
async def set_mode(room_id: str, command: ModeCommand, request: Request):
    room = require_room(room_id)
    require_control(request, room_id)
    require_online(room)
    if config.MOCK_MODE:
        await asyncio.sleep(.5)
        room_service.states[room_id]["mode"] = command.mode
    else:
        await board_command(request, room_id, {"mode": command.mode})
    room_service.states[room_id]["last_control_source"] = "dashboard"
    room_service.record_event(room_id, "mode_changed", "dashboard", mode=command.mode, user=request.state.user["username"])
    await manager.broadcast(snapshot())
    return {"status": "confirmed", "room": require_room(room_id)}


@app.post("/api/rooms/{room_id}/relays")
@app.post("/api/rooms/{room_id}/control")
async def control(room_id: str, command: ControlCommand, request: Request):
    room = require_room(room_id)
    require_control(request, room_id)
    require_online(room)
    if room.get("mode") == "auto":
        # Never switch to MANUAL on the user's behalf: they change the mode first.
        raise HTTPException(409, "Phòng đang ở chế độ AUTO, ESP32 tự điều khiển đèn. Chuyển sang MANUAL trước khi bật/tắt.")
    payload = command.model_dump(exclude_none=True)
    if config.MOCK_MODE:
        await asyncio.sleep(.5)
        room_service.states[room_id].update(payload)
    else:
        await board_command(request, room_id, payload)  # the ACK / state already set the real relay values
    room_service.states[room_id]["last_control_source"] = "dashboard"
    room_service.record_event(room_id, "relay_changed", "dashboard", user=request.state.user["username"], **payload)
    room_service.persist(room_service.states[room_id])
    await manager.broadcast(snapshot())
    return {"status": "confirmed", "success": True, "room": require_room(room_id)}


@app.post("/api/rooms/{room_id}/speaker")
async def speaker(room_id: str, command: SpeakerCommand, request: Request):
    room = require_room(room_id)
    require_control(request, room_id)
    require_online(room)
    if config.MOCK_MODE:
        room_service.states[room_id]["speaker"] = True
        await manager.broadcast(snapshot())
        await asyncio.sleep(1)
    else:
        await board_command(request, room_id, command.model_dump())
    room_service.states[room_id]["speaker"] = False
    await manager.broadcast(snapshot())
    return {"success": True, "message": "Đã phát cảnh báo"}


@app.post("/api/rooms/{room_id}/alarm/mute")
async def mute_alarm(room_id: str, request: Request):
    require_room(room_id)
    require_control(request, room_id)
    if not smoke_alarm.mute(room_id, request.state.user["username"]):
        raise HTTPException(409, "Phòng này không có báo động khói")
    await manager.broadcast(snapshot())
    return {"success": True, "room": require_room(room_id)}


@app.get("/api/system/status")
def status():
    return system_status()


@app.get("/api/gateway/status")
def gateway_status():
    received = time.monotonic() - bridge.gateway_rx if bridge.gateway else None
    return {"mock_mode": config.MOCK_MODE, "mqtt_connected": bridge.connected, "online": bridge.gateway_online(),
            "received_seconds_ago": round(received, 1) if received is not None else None, "status": bridge.gateway or None}


@app.get("/api/rooms/{room_id}/events")
def room_events(room_id: str, limit: int = Query(20, ge=1, le=200)):
    require_room(room_id)
    return room_service.list_events(room_id, limit)


@app.get("/api/settings")
def settings():
    return database.get_settings()


@app.put("/api/settings")
async def update_settings(data: Settings, request: Request):
    if request.state.user["role"] != "admin":
        raise HTTPException(403, "Chỉ quản trị viên được đổi cấu hình")
    database.save_settings(data.model_dump())
    await manager.broadcast(snapshot())
    return {"success":True,"settings":database.get_settings()}


@app.get("/api/rooms/{room_id}/camera")
def camera(room_id: str):
    require_room(room_id)
    return camera_service.camera_config(room_id)


@app.get("/api/rooms/{room_id}/camera/stream")
async def camera_preview(room_id: str, request: Request):
    require_room(room_id)
    relay = await camera_relay.open_preview(room_id)
    token = request.cookies.get(auth.COOKIE)
    return StreamingResponse(camera_relay.preview(relay, request, lambda: auth.session_user(token) is not None),
                             media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/rooms/{room_id}/faces")
def faces(room_id: str):
    require_room(room_id)
    with database.connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM face_events WHERE room_id=? ORDER BY created_at DESC LIMIT 3",(room_id,))]


async def reject_unauthenticated(socket):
    """WebSockets use the same session cookie; 4401 tells the page to show the sign-in form."""
    if auth.session_user(socket.cookies.get(auth.COOKIE)) is not None:
        return False
    await socket.accept()
    await socket.close(code=4401)
    return True


@app.websocket("/ws/realtime")
async def realtime(socket: WebSocket):
    if await reject_unauthenticated(socket):
        return
    await manager.connect(socket)
    try:
        await socket.send_json(snapshot())
        while True:
            await socket.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        manager.disconnect(socket)


@app.websocket("/ws/ai")
async def ai_overlay(socket: WebSocket):
    """Relays AI boxes (never video) so browsers do not reach the unauthenticated AI service directly."""
    import websockets
    if await reject_unauthenticated(socket):
        return
    await socket.accept()
    try:
        if config.AI_SERVICE_URL:
            # http://host -> ws://host, https://host -> wss://host
            async with websockets.connect("ws" + config.AI_SERVICE_URL[4:] + "/ws/ai", open_timeout=3) as upstream:
                async for message in upstream:
                    await socket.send_json(ai_service.overlay(json.loads(message)))
    except (OSError, ValueError, websockets.WebSocketException, WebSocketDisconnect, RuntimeError):
        pass
    finally:
        with suppress(RuntimeError, OSError):
            await socket.close()


@app.get("/")
def index():
    return FileResponse(config.ROOT / "frontend" / "index.html")


app.mount("/", StaticFiles(directory=str(config.ROOT / "frontend"), html=True), name="frontend")
