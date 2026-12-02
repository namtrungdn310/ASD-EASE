from app.services.async_work import owned_worker
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession
from app.db.database import get_db, SessionLocal
from app.db.models import Session
from app.schemas.session import SessionResponse, SessionStart, SessionStop
from app.schemas.control import Identifier
from app.services.session_service import start_session, stop_session
from app.services.session_service import serialize
from app.core.security import operator_auth
from app.core.wire import read_json, validate

router = APIRouter(tags=["sessions"], dependencies=[Depends(operator_auth)])


@router.post("/sessions/start", response_model=SessionResponse)
async def start(request: Request, response: Response):
    payload = validate(SessionStart, await read_json(request))
    identity = request.app.state.registry.identity(payload.device_id)
    def persist():
        with SessionLocal() as db:
            return start_session(db, payload, identity, request.app.state.settings)
    result, response.status_code = await owned_worker(persist)
    return result


@router.post("/sessions/stop", response_model=SessionResponse)
async def stop(request: Request, response: Response):
    payload = validate(SessionStop, await read_json(request))
    def persist():
        with SessionLocal() as db:
            return stop_session(db, payload.session_id, request.app.state.registry, request.app.state.settings)
    result, response.status_code = await owned_worker(persist)
    return result


@router.get("/sessions", response_model=list[SessionResponse])
def list_sessions(device_id: Identifier | None = None, limit: int = Query(100, ge=1, le=500),
                  offset: int = Query(0, ge=0, le=1_000_000), db: DBSession = Depends(get_db)):
    query = select(Session)
    if device_id is not None:
        query = query.where(Session.device_id == device_id)
    query = query.order_by(Session.active.desc(), Session.requested_at.desc(), Session.session_id).offset(offset).limit(limit)
    return [serialize(row) for row in db.scalars(query)]

