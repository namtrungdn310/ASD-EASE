from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Device
from app.core.security import operator_auth
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from typing import Literal

class MeasurementReset(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reset_kind: Literal['SAME_SUBJECT','NEW_SUBJECT']='SAME_SUBJECT'
    subject_id: str | None=Field(default=None,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
    restart_capture: StrictBool=False
    monitoring_id: str | None=Field(default=None,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')

router = APIRouter(tags=["devices"], dependencies=[Depends(operator_auth)])


@router.get("/devices")
def devices(request: Request, db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Device).order_by(Device.device_id)).all()
    by_id = {d.device_id: {"device_id": d.device_id, "last_seen_at": d.last_telemetry_at,
              "firmware_version": d.firmware_version, "data_origin": d.data_origin} for d in rows}
    # Thiết bị đã đăng ký vẫn xuất hiện trước gói đo đầu tiên. Không lộ credential.
    for identity in request.app.state.registry.entries:
        by_id.setdefault(identity.device_id, {"device_id": identity.device_id, "last_seen_at": None,
                          "firmware_version": None, "data_origin": identity.data_origin})
    return sorted(by_id.values(), key=lambda row: row["device_id"])


@router.post("/devices/{device_id}/ai-reset")
def reset_device_ai(device_id: str, request: Request, body: MeasurementReset | None=None) -> dict:
    identity = request.app.state.registry.identity(device_id, "DEVICE")
    if identity.transport != "mqtt":
        raise HTTPException(409, "TRANSPORT_UNSUPPORTED")
    if body and body.restart_capture:
        if body.reset_kind!='SAME_SUBJECT' or not body.monitoring_id:
            raise HTTPException(422,'MONITORING_RESET_INVALID')
        operation=request.app.state.mqtt.request_ai_reset(identity,'SAME_SUBJECT',None,True,body.monitoring_id)
    elif body and body.reset_kind=='NEW_SUBJECT':
        operation=request.app.state.mqtt.request_ai_reset(identity,body.reset_kind,body.subject_id)
    else:
        operation=request.app.state.mqtt.request_ai_reset(identity)
    if not operation:
        raise HTTPException(503, "MQTT_UNAVAILABLE")
    return {"accepted": True, **operation, "action": "AI_RESET"}


@router.get('/devices/{device_id}/ai-reset/{command_id}')
def ai_reset_status(device_id: str,command_id: str,request: Request):
    request.app.state.registry.identity(device_id,'DEVICE')
    return request.app.state.mqtt.ai_reset_status(device_id,command_id)

