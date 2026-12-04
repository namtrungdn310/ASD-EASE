from fastapi import WebSocket
import asyncio
from collections.abc import Callable, Awaitable


class WebSocketManager:
    def __init__(self) -> None:
        self.connections: list[WebSocket] = []
        self.queues = {}
        self.workers = {}
        self.send_locks = {}
        self.coalesced = 0
        self.subscriptions = {}

    async def connect(self, websocket: WebSocket, device_id: str | None = None) -> None:
        await websocket.accept()
        self.connections.append(websocket)
        self.subscriptions[websocket] = device_id
        self.queues[websocket] = asyncio.Queue(maxsize=1)
        self.send_locks[websocket] = asyncio.Lock()
        self.workers[websocket] = asyncio.create_task(self._pump(websocket))

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.connections:
            self.connections.remove(websocket)
        self.queues.pop(websocket, None)
        self.subscriptions.pop(websocket, None)
        self.send_locks.pop(websocket, None)
        worker = self.workers.pop(websocket, None)
        if worker and worker is not asyncio.current_task(): worker.cancel()

    async def _send(self, websocket: WebSocket, message: Callable[[], Awaitable[None]]) -> bool:
        try:
            lock = self.send_locks.get(websocket)
            if lock:
                async with lock:
                    await asyncio.wait_for(message(), timeout=2)
            else:
                await asyncio.wait_for(message(), timeout=2)
            return True
        except Exception:
            # Bỏ khỏi danh sách thôi có thể để browser mắc kẹt ở trạng thái OPEN.
            self.disconnect(websocket)
            try:
                await asyncio.wait_for(websocket.close(code=1011), timeout=1)
            except Exception:
                pass
            return False

    async def heartbeat(self, websocket: WebSocket) -> bool:
        return await self._send(websocket, lambda: websocket.send_text("pong"))

    async def _pump(self, connection):
        queue = self.queues[connection]
        try:
            while True:
                payload = await queue.get()
                if not await self._send(connection, lambda: connection.send_json(payload)): break
        except asyncio.CancelledError:
            pass
        finally:
            self.disconnect(connection)

    async def broadcast(self, payload: dict) -> None:
        for connection in tuple(self.connections):
            device = self.subscriptions.get(connection)
            if device is not None and payload.get('device_id') != device:
                continue
            queue = self.queues.get(connection)
            if queue is None: continue
            if queue.full():
                queue.get_nowait()
                self.coalesced += 1
            queue.put_nowait(payload)
        # Mỗi client có worker riêng, không giữ luồng nhận chung khi client chậm.

    async def shutdown(self):
        workers = list(self.workers.values())
        for connection in tuple(self.connections): self.disconnect(connection)
        if workers: await asyncio.gather(*workers, return_exceptions=True)



manager = WebSocketManager()

