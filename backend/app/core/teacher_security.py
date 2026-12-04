"""Phiên giáo viên có phạm vi, PIN một lần/hạn ngắn; DB chỉ giữ hash bí mật."""
import hashlib
import hmac
import time
from fastapi import HTTPException, Request
from app.core.security import operator_allowed
from app.db.database import SessionLocal
from app.services.operational_store import read_record

TEACHER_COOKIE = "asd_teacher"


def pin_hash(settings, pair_id, pin):
    return hmac.new(settings.cookie_secret.get_secret_value().encode(), f"{pair_id}:{pin}".encode(), hashlib.sha256).hexdigest()


def alert_principal(request: Request):
    if operator_allowed(request):
        return {"role": "operator", "devices": None}
    token = request.cookies.get(TEACHER_COOKIE, "")
    if not token:
        raise HTTPException(401, "TEACHER_AUTH_REQUIRED")
    origin = request.headers.get("origin")
    if origin and origin not in request.app.state.settings.cors_origin_list:
        raise HTTPException(403, "ORIGIN_NOT_ALLOWED")
    if request.method not in {"GET", "HEAD"} and origin not in request.app.state.settings.cors_origin_list:
        raise HTTPException(403, "ORIGIN_REQUIRED")
    with SessionLocal() as db:
        record = read_record(db, "teacher_session", hashlib.sha256(token.encode()).hexdigest())
    if not record or record["revoked"] or record["expires_at"] <= time.time():
        raise HTTPException(401, "TEACHER_SESSION_EXPIRED")
    return {"role": "teacher", "devices": record["devices"]}


def require_device(principal, device_id):
    if principal["devices"] is not None and device_id not in principal["devices"]:
        raise HTTPException(403, "DEVICE_OUT_OF_SCOPE")
