"""Đăng ký Web Push theo phiên và thiết bị; không tạo cảnh báo thử."""
import time
from typing import Annotated
from fastapi import APIRouter, Depends, Request, Response, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from app.core.teacher_security import TEACHER_COOKIE, alert_principal, require_device
from app.services.web_push import endpoint_id
from app.services.operational_store import read_record

router = APIRouter(tags=["web-push"])
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class PushEndpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=10, max_length=4096)


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(min_length=80, max_length=100, pattern=r"^[A-Za-z0-9_-]+=*$")
    auth: str = Field(min_length=20, max_length=30, pattern=r"^[A-Za-z0-9_-]+=*$")


class PushRegistration(PushEndpoint):
    keys: PushKeys
    device_ids: list[Identifier] = Field(min_length=1, max_length=20)


def owner(request, principal):
    settings = request.app.state.settings
    if principal["role"] == "operator":
        return "operator:" + endpoint_id(settings.operator_token.get_secret_value()), time.time() + settings.teacher_session_seconds
    digest = endpoint_id(request.cookies.get(TEACHER_COOKIE, ""))
    with request.app.state.web_push.sessions() as db:
        session = read_record(db, "teacher_session", digest)
    if not session or session['revoked'] or session['expires_at'] <= time.time():
        raise HTTPException(401, 'TEACHER_SESSION_EXPIRED')
    return "teacher:" + digest, session["expires_at"]


@router.get("/alerts/push/config")
def config(request: Request, response: Response, principal=Depends(alert_principal)):
    response.headers['Cache-Control'] = 'no-store'
    return request.app.state.web_push.config()


@router.post("/alerts/push/subscriptions")
def subscribe(payload: PushRegistration, request: Request, response: Response, principal=Depends(alert_principal)):
    response.headers['Cache-Control'] = 'no-store'
    for device in payload.device_ids:
        require_device(principal, device)
        request.app.state.registry.identity(device, "DEVICE")
    identity, expires = owner(request, principal)
    return request.app.state.web_push.register(identity, expires, payload.endpoint, payload.keys.model_dump(), payload.device_ids)


@router.post("/alerts/push/status")
def status(payload: PushEndpoint, request: Request, response: Response, principal=Depends(alert_principal)):
    response.headers['Cache-Control'] = 'no-store'
    return request.app.state.web_push.status(owner(request, principal)[0], payload.endpoint)


@router.delete("/alerts/push/subscriptions")
def unsubscribe(payload: PushEndpoint, request: Request, response: Response, principal=Depends(alert_principal)):
    response.headers['Cache-Control'] = 'no-store'
    return request.app.state.web_push.unsubscribe(owner(request, principal)[0], payload.endpoint)
