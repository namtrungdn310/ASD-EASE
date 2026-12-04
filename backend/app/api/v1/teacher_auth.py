import hashlib
import math
import secrets
import time
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session
from app.core.security import operator_auth, secret_matches
from app.core.teacher_security import TEACHER_COOKIE, alert_principal, pin_hash
from app.db.database import get_db
from app.services.operational_store import read_record, write_record
from app.services.transactions import write_transaction
from app.services.teacher_sessions import client_label, display_name, session_list

router = APIRouter(tags=["teacher auth"])
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]

class Pairing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_ids: list[Identifier] = Field(min_length=1,max_length=20)
    previous_pair_id: Identifier | None = None

class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pair_id: Identifier
    pin: str = Field(pattern=r"^\d{6}$")


class PhoneName(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    display_name: str = Field(min_length=1, max_length=48)

    @field_validator('display_name')
    @classmethod
    def printable(cls, value):
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError('Tên không được chứa ký tự điều khiển')
        return value

@router.get("/auth/teacher/me")
def me(request: Request, principal=Depends(alert_principal)):
    devices = principal["devices"]
    if devices is None: devices = [d.device_id for d in request.app.state.registry.entries if d.data_origin == "DEVICE"]
    return {"role": principal["role"], "device_ids": devices}

@router.post("/auth/teacher/pairing", dependencies=[Depends(operator_auth)])
def pairing(body: Pairing, request: Request, response: Response, db: Session = Depends(get_db)):
    devices=sorted(set(body.device_ids))
    for device in devices: request.app.state.registry.identity(device,"DEVICE")
    pair_id, pin=secrets.token_hex(16), f"{secrets.randbelow(1000000):06d}"
    with write_transaction(db):
        if body.previous_pair_id:
            previous = read_record(db, 'teacher_pair', body.previous_pair_id)
            if previous:
                if sorted(previous['devices']) != devices:
                    raise HTTPException(409, 'PAIR_DEVICE_MISMATCH')
                previous['revoked'] = True
                write_record(db, 'teacher_pair', body.previous_pair_id, previous)
        write_record(db,"teacher_pair",pair_id,{"devices":devices,"pin_hash":pin_hash(request.app.state.settings,pair_id,pin),
            "expires_at":time.time()+300,"attempts":0,"consumed":False})
    response.headers['Cache-Control'] = 'no-store'
    return {"pair_id":pair_id,"pin":pin,"expires_in_seconds":300,"device_ids":devices,
            "public_origin":request.app.state.settings.pwa_public_origin}

@router.get('/auth/teacher/pairing/{pair_id}', dependencies=[Depends(operator_auth)])
def pairing_status(pair_id: Identifier, response: Response, db: Session = Depends(get_db)):
    pair = read_record(db, 'teacher_pair', pair_id)
    if not pair:
        raise HTTPException(404, 'PAIR_NOT_FOUND')
    remaining = max(0, math.ceil(pair['expires_at'] - time.time()))
    state = ('replaced' if pair.get('revoked') else 'used' if pair['consumed'] else
             'expired' if remaining == 0 else 'locked' if pair['attempts'] >= 5 else 'available')
    response.headers['Cache-Control'] = 'no-store'
    return {'state': state, 'expires_in_seconds': remaining}

@router.post("/auth/teacher/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    settings=request.app.state.settings
    if request.headers.get("origin") not in settings.cors_origin_list: raise HTTPException(403,"ORIGIN_NOT_ALLOWED")
    error=None
    token=secrets.token_urlsafe(32)
    with write_transaction(db):
        pair=read_record(db,"teacher_pair",body.pair_id)
        if not pair or pair["expires_at"]<=time.time() or pair["consumed"] or pair.get('revoked') or pair["attempts"]>=5:
            error="PIN_EXPIRED_OR_LOCKED"
        elif not secret_matches(pair["pin_hash"],pin_hash(settings,body.pair_id,body.pin)):
            pair["attempts"]+=1
            write_record(db,"teacher_pair",body.pair_id,pair)
            error="PIN_INVALID"
        else:
            pair["consumed"]=True
            write_record(db,"teacher_pair",body.pair_id,pair)
            now = time.time()
            label = client_label(request.headers.get('user-agent', ''))
            write_record(db,"teacher_session",hashlib.sha256(token.encode()).hexdigest(),
                         {"devices":pair["devices"],"expires_at":now+settings.teacher_session_seconds,"revoked":False,
                          "created_at":now,"last_seen_at":now,"client_label":label,"display_name":label})
    if error: raise HTTPException(401,error)
    response.set_cookie(TEACHER_COOKIE,token,max_age=settings.teacher_session_seconds,httponly=True,secure=settings.cookie_secure,samesite="lax",path="/api/v1")
    response.headers["Cache-Control"]="no-store"
    return {"authenticated":True,"role":"teacher","device_ids":pair["devices"],"expires_in_seconds":settings.teacher_session_seconds}

@router.get("/auth/teacher/sessions",dependencies=[Depends(operator_auth)])
def sessions(request: Request, device_id: Identifier | None = None, db: Session = Depends(get_db)):
    response = session_list(db, device_id, push_enabled=request.app.state.settings.web_push_enabled)
    return response


@router.patch('/auth/teacher/sessions/{session_id}', dependencies=[Depends(operator_auth)])
def rename(session_id: str, body: PhoneName, db: Session = Depends(get_db)):
    with write_transaction(db):
        value = read_record(db, 'teacher_session', session_id)
        if not value:
            raise HTTPException(404, 'SESSION_NOT_FOUND')
        value['display_name'] = body.display_name
        write_record(db, 'teacher_session', session_id, value)
    return {'display_name': body.display_name}


@router.post('/auth/teacher/heartbeat')
def heartbeat(request: Request, principal=Depends(alert_principal), db: Session = Depends(get_db)):
    if principal['role'] != 'teacher':
        return {'recorded': False}
    key = hashlib.sha256(request.cookies.get(TEACHER_COOKIE, '').encode()).hexdigest()
    now = time.time()
    with write_transaction(db):
        value = read_record(db, 'teacher_session', key)
        if not value or value['revoked'] or value['expires_at'] <= now:
            raise HTTPException(401, 'TEACHER_SESSION_EXPIRED')
        # Throttle writes independently of the phone's fast alert polling.
        if now - (value.get('last_seen_at') or 0) >= 20 or not value.get('client_label') or not value.get('display_name'):
            # Freeze the already displayed legacy name before adopting client metadata.
            value['display_name'] = display_name(value, key)
            value['last_seen_at'] = now
            if not value.get('client_label'):
                value['client_label'] = client_label(request.headers.get('user-agent', ''))
            write_record(db, 'teacher_session', key, value)
    return {'recorded': True}

@router.delete("/auth/teacher/sessions/{session_id}",dependencies=[Depends(operator_auth)])
def revoke(session_id: str,db: Session = Depends(get_db)):
    with write_transaction(db):
        value=read_record(db,"teacher_session",session_id)
        if not value: raise HTTPException(404,"SESSION_NOT_FOUND")
        value["revoked"]=True
        write_record(db,"teacher_session",session_id,value)
    return {"revoked":True}

@router.post("/auth/teacher/logout")
def logout(request: Request,response: Response,db: Session=Depends(get_db)):
    if request.headers.get("origin") not in request.app.state.settings.cors_origin_list: raise HTTPException(403,"ORIGIN_NOT_ALLOWED")
    token=request.cookies.get(TEACHER_COOKIE,"")
    if token:
        with write_transaction(db):
            key=hashlib.sha256(token.encode()).hexdigest()
            value=read_record(db,"teacher_session",key)
            if value:
                value["revoked"]=True
                write_record(db,"teacher_session",key,value)
    response.delete_cookie(TEACHER_COOKIE,path="/api/v1")
    return {"authenticated":False}
