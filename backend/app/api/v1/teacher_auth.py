import hashlib
import json
import secrets
import time
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.security import operator_auth, secret_matches
from app.core.teacher_security import TEACHER_COOKIE, alert_principal, pin_hash
from app.db.database import get_db
from app.db.models import OperationalRecord
from app.services.operational_store import read_record, write_record
from app.services.transactions import write_transaction

router = APIRouter(tags=["teacher auth"])
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]

class Pairing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_ids: list[Identifier] = Field(min_length=1,max_length=20)

class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pair_id: Identifier
    pin: str = Field(pattern=r"^\d{6}$")

@router.get("/auth/teacher/me")
def me(request: Request, principal=Depends(alert_principal)):
    devices = principal["devices"]
    if devices is None: devices = [d.device_id for d in request.app.state.registry.entries if d.data_origin == "DEVICE"]
    return {"role": principal["role"], "device_ids": devices}

@router.post("/auth/teacher/pairing", dependencies=[Depends(operator_auth)])
def pairing(body: Pairing, request: Request, db: Session = Depends(get_db)):
    devices=sorted(set(body.device_ids))
    for device in devices: request.app.state.registry.identity(device,"DEVICE")
    pair_id, pin=secrets.token_hex(16), f"{secrets.randbelow(1000000):06d}"
    with write_transaction(db):
        write_record(db,"teacher_pair",pair_id,{"devices":devices,"pin_hash":pin_hash(request.app.state.settings,pair_id,pin),
            "expires_at":time.time()+300,"attempts":0,"consumed":False})
    return {"pair_id":pair_id,"pin":pin,"expires_in_seconds":300,"device_ids":devices}

@router.post("/auth/teacher/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    settings=request.app.state.settings
    if request.headers.get("origin") not in settings.cors_origin_list: raise HTTPException(403,"ORIGIN_NOT_ALLOWED")
    error=None
    token=secrets.token_urlsafe(32)
    with write_transaction(db):
        pair=read_record(db,"teacher_pair",body.pair_id)
        if not pair or pair["expires_at"]<=time.time() or pair["consumed"] or pair["attempts"]>=5:
            error="PIN_EXPIRED_OR_LOCKED"
        elif not secret_matches(pair["pin_hash"],pin_hash(settings,body.pair_id,body.pin)):
            pair["attempts"]+=1
            write_record(db,"teacher_pair",body.pair_id,pair)
            error="PIN_INVALID"
        else:
            pair["consumed"]=True
            write_record(db,"teacher_pair",body.pair_id,pair)
            write_record(db,"teacher_session",hashlib.sha256(token.encode()).hexdigest(),
                         {"devices":pair["devices"],"expires_at":time.time()+3600,"revoked":False})
    if error: raise HTTPException(401,error)
    response.set_cookie(TEACHER_COOKIE,token,max_age=3600,httponly=True,secure=settings.cookie_secure,samesite="lax",path="/api/v1")
    response.headers["Cache-Control"]="no-store"
    return {"authenticated":True,"role":"teacher","device_ids":pair["devices"],"expires_in_seconds":3600}

@router.get("/auth/teacher/sessions",dependencies=[Depends(operator_auth)])
def sessions(db: Session = Depends(get_db)):
    rows=db.scalars(select(OperationalRecord).where(OperationalRecord.namespace=="teacher_session")).all()
    return [{"session_id":r.key,**json.loads(r.payload_json)} for r in rows]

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
