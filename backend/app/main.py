import sys
if sys.platform == "win32":
    import asyncio
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1 import alerts, annotations, auth, dataset_capture, device_control, devices, events, health, raw_data, sessions, telemetry, websocket
from app.core.config import get_settings
from app.db.database import SessionLocal, engine
from app.db.migrations import upgrade
from app.core.security import Registry
from app.services.mqtt_runtime import MQTTRuntime
from app.api.v1 import teacher_auth
from app.api.v1 import web_push
from app.api.v1 import teacher_telemetry
from app.services.web_push import WebPushService
from pathlib import Path
import logging


@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.settings = settings
    application.state.registry = Registry(settings.device_registry_file)
    if settings.auto_session_enabled:
        identity = application.state.registry.identity(settings.auto_session_device_id, "DEVICE")
        if identity.transport != "mqtt":
            raise ValueError("Phiên tự động chỉ áp dụng cho thiết bị DEVICE qua MQTT")
    for identity in application.state.registry.entries:
        if identity.mqtt_username == settings.mqtt_username or identity.http_token in {settings.operator_token, settings.cookie_secret}:
            raise ValueError("Thiết bị phải có tài khoản/token riêng, không dùng credential backend/người vận hành")
    if engine.url.database and engine.url.database != ":memory:":
        Path(engine.url.database).parent.mkdir(parents=True, exist_ok=True)
    backup = upgrade(engine)
    if backup:
        logging.getLogger(__name__).warning("Đã sao lưu DB trước migration: %s", backup)
    runtime = MQTTRuntime(settings, application.state.registry, SessionLocal)
    from app.services.teacher_alert_service import teacher_alert_manager
    teacher_alert_manager.bind_storage(SessionLocal)
    push_service = WebPushService(settings, SessionLocal)
    application.state.web_push = push_service
    teacher_alert_manager.bind_web_push(push_service)
    push_service.start()
    teacher_alert_manager.start()
    application.state.mqtt = runtime
    try:
        await runtime.start()
        yield
    finally:
        try:
            await runtime.stop()
        finally:
            try:
                await teacher_alert_manager.shutdown()
            finally:
                await push_service.shutdown()
                try:
                    await websocket.manager.shutdown()
                finally:
                    engine.dispose()


settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"] ,
    allow_headers=["*"] ,
)
for router in (health.router, auth.router, alerts.router, dataset_capture.router, device_control.router, telemetry.router, raw_data.router, devices.router, sessions.router, annotations.router, events.router, websocket.router):
    app.include_router(router, prefix="/api/v1")
app.include_router(teacher_auth.router, prefix="/api/v1")
app.include_router(web_push.router, prefix="/api/v1")
app.include_router(teacher_telemetry.router, prefix="/api/v1")
