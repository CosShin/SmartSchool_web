import asyncio
from fastapi import WebSocket


class WebSocketManager:
    def __init__(self):
        self.clients = set()

    async def connect(self, socket: WebSocket):
        await socket.accept()
        self.clients.add(socket)

    def disconnect(self, socket):
        self.clients.discard(socket)

    async def broadcast(self, payload):
        async def send(socket):
            try:
                await asyncio.wait_for(socket.send_json(payload), timeout=2)
            except Exception:
                self.disconnect(socket)
        await asyncio.gather(*(send(socket) for socket in list(self.clients)))


manager = WebSocketManager()
