from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.services.websocket_manager import manager
from app.core.security import operator_allowed

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/live")
async def live(websocket: WebSocket) -> None:
    if not operator_allowed(websocket):
        await websocket.close(code=1008)
        return
    device_id = getattr(websocket, 'query_params', {}).get('device_id')
    if device_id:
        from app.schemas.control import Identifier
        from pydantic import TypeAdapter, ValidationError
        try:
            TypeAdapter(Identifier).validate_python(device_id)
        except ValidationError:
            await websocket.close(code=1008)
            return
    await manager.connect(websocket, device_id)
    try:
        while True:
            message = await websocket.receive_text()
            if not operator_allowed(websocket):
                await websocket.close(code=1008)
                break
            if message == "ping" and not await manager.heartbeat(websocket):
                break
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)

