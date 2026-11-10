import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()


@router.websocket("/ws/ai")
async def ai_websocket(websocket: WebSocket):
    await websocket.accept()
    runtime = websocket.app.state.runtime
    interval = 1 / runtime.settings.web_result_fps
    incoming = asyncio.create_task(websocket.receive())
    try:
        while True:
            if incoming.done():
                if incoming.result()["type"] == "websocket.disconnect":
                    break
                incoming = asyncio.create_task(websocket.receive())
            # One awaited send per client; there is no per-client queue/backlog. A slow
            # consumer is disconnected instead of holding an ever-growing result history.
            await asyncio.wait_for(websocket.send_json(runtime.results()), timeout=3)
            await asyncio.wait({incoming}, timeout=interval)
    except (WebSocketDisconnect, RuntimeError):
        pass
    except TimeoutError:
        try:
            await websocket.close(code=1013, reason="Client is too slow")
        except RuntimeError:
            pass
    finally:
        incoming.cancel()
        await asyncio.gather(incoming, return_exceptions=True)
