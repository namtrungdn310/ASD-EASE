"""Kết nối lỗi phải đóng rõ; heartbeat không cần có dữ liệu cảm biến."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from starlette.websockets import WebSocketDisconnect
from app.services.websocket_manager import WebSocketManager

class Socket(SimpleNamespace):
    __hash__ = object.__hash__


def test_failed_subscriber_is_closed_and_other_subscribers_keep_receiving():
    async def run():
        manager = WebSocketManager()
        failed = Socket(accept=AsyncMock(), send_json=AsyncMock(side_effect=OSError("closed transport")), close=AsyncMock())
        healthy = Socket(accept=AsyncMock(), send_json=AsyncMock(), close=AsyncMock())
        await manager.connect(failed)
        await manager.connect(healthy)
        frame = {"test": "synthetic transport fixture"}
        await manager.broadcast(frame)
        await asyncio.sleep(0.02)
        failed.close.assert_awaited_once()
        healthy.send_json.assert_awaited_once_with(frame)
        assert manager.connections == [healthy]
        await manager.shutdown()
    asyncio.run(run())


def test_authenticated_websocket_answers_ping_without_telemetry(monkeypatch):
    import app.api.v1.websocket as endpoint
    monkeypatch.setattr(endpoint, "operator_allowed", lambda connection: True)
    socket = Socket(accept=AsyncMock(), close=AsyncMock(), send_text=AsyncMock(),
                             receive_text=AsyncMock(side_effect=["ping", WebSocketDisconnect(1000)]))
    asyncio.run(endpoint.live(socket))
    socket.send_text.assert_awaited_once_with("pong")
    assert socket not in endpoint.manager.connections


def test_slow_subscriber_cannot_delay_live_and_queue_is_bounded():
    async def run():
        manager = WebSocketManager()
        blocked = asyncio.Event()
        async def slow_send(_): await blocked.wait()
        slow = Socket(accept=AsyncMock(), send_json=slow_send, close=AsyncMock())
        fast = Socket(accept=AsyncMock(), send_json=AsyncMock(), close=AsyncMock())
        await manager.connect(slow)
        await manager.connect(fast)
        for i in range(100): await manager.broadcast({"seq": i})
        await asyncio.sleep(0.02)
        fast.send_json.assert_awaited_with({"seq": 99})
        assert manager.coalesced > 0
        assert all(q.qsize() <= 1 for q in manager.queues.values())
        await manager.shutdown()
    asyncio.run(run())
