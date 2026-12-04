from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Event
from app.schemas.event import EventResponse
from app.core.security import operator_auth
from app.core.teacher_security import alert_principal, require_device
from app.services.ai_report_service import event_history
from app.services.report_index import report_page, clear_report_period
from app.services.report_period import parse_report_period

router = APIRouter(tags=["events"])


@router.get("/events", response_model=list[EventResponse], dependencies=[Depends(operator_auth)])
def events(device_id: str | None = None, attention_only: bool = False, db: Session = Depends(get_db)):
    query = select(Event)
    if device_id is not None:
        query = query.where(Event.device_id == device_id)
    if attention_only:
        query = query.where(Event.state == "ATTENTION", Event.probability.is_not(None))
    return db.scalars(query.order_by(Event.created_at.desc(), Event.id.desc()).limit(100)).all()


@router.get("/reports/ai")
def ai_report(device_id: str, page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
              period_kind: Literal['day', 'month'] | None = None, period: str | None = None,
              db: Session = Depends(get_db), principal=Depends(alert_principal)):
    require_device(principal, device_id)
    return report_page(db, device_id, page, page_size, parse_report_period(period_kind, period))


@router.get("/reports/ai/{event_id}/history")
def ai_report_history(event_id: int, device_id: str, db: Session = Depends(get_db), principal=Depends(alert_principal)):
    require_device(principal, device_id)
    return event_history(db, device_id, event_id)


@router.delete("/reports/ai")
def clear_ai_reports(device_id: str, period_kind: Literal['day', 'month'], period: str,
                     through_event_id: int = Query(..., ge=0), expected_count: int = Query(..., ge=1),
                     scope_revision: str = Query(..., pattern=r'^[a-f0-9]{32}$'),
                     db: Session = Depends(get_db), principal=Depends(alert_principal)):
    require_device(principal, device_id)
    scope = parse_report_period(period_kind, period)
    if scope is None:
        raise HTTPException(422, 'REPORT_PERIOD_REQUIRED')
    return clear_report_period(db, device_id, scope, through_event_id, expected_count, scope_revision)


@router.delete("/reports/ai/all")
def clear_all_ai_reports(device_id: str,
                         through_event_id: int = Query(..., ge=1), expected_count: int = Query(..., ge=1),
                         scope_revision: str = Query(..., pattern=r'^[a-f0-9]{32}$'),
                         db: Session = Depends(get_db), principal=Depends(alert_principal)):
    require_device(principal, device_id)
    return clear_report_period(db, device_id, None, through_event_id, expected_count, scope_revision)

