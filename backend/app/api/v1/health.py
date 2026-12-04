from fastapi import APIRouter, Depends, Request
from app.core.security import operator_auth
from datetime import datetime, timezone, timedelta
from sqlalchemy import select, text, func
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Device

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "local-receiver", "schema_version": "1.0"}


@router.get("/health/mqtt", dependencies=[Depends(operator_auth)])
def mqtt_health(request: Request):
    return request.app.state.mqtt.status()


@router.get("/health/ready", dependencies=[Depends(operator_auth)])
def ready(request: Request, db: Session = Depends(get_db)):
    db.execute(text('SELECT 1'))
    mqtt=request.app.state.mqtt.status()
    fresh=db.scalar(select(func.count()).select_from(Device).where(
        Device.last_telemetry_at>=datetime.now(timezone.utc)-timedelta(seconds=5)))
    return {"http_ready":True,"database_ready":True,"broker_connected":mqtt['connected'],
            "synchronized_devices":mqtt['synchronized_devices'],"fresh_devices":fresh,
            "freshness_seconds":5}

