from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db.models import Event, AiReportEpisode, AiReportInference, OperationalRecord
from app.services.transactions import write_transaction
from app.schemas.event import EventResponse
from app.core.security import operator_auth
from app.services.ai_report_service import event_history
from app.services.report_index import report_page

router = APIRouter(tags=["events"], dependencies=[Depends(operator_auth)])


@router.get("/events", response_model=list[EventResponse])
def events(device_id: str | None = None, attention_only: bool = False, db: Session = Depends(get_db)):
    query = select(Event)
    if device_id is not None:
        query = query.where(Event.device_id == device_id)
    if attention_only:
        query = query.where(Event.state == "ATTENTION", Event.probability.is_not(None))
    return db.scalars(query.order_by(Event.created_at.desc(), Event.id.desc()).limit(100)).all()


@router.get("/reports/ai")
def ai_report(device_id: str, page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
              db: Session = Depends(get_db)):
    return report_page(db, device_id, page, page_size)


@router.get("/reports/ai/{event_id}/history")
def ai_report_history(event_id: int, device_id: str, db: Session = Depends(get_db)):
    return event_history(db, device_id, event_id)


@router.delete("/reports/ai")
def clear_ai_reports(device_id: str, db: Session = Depends(get_db)):
    with write_transaction(db):
        episodes=select(AiReportEpisode.id).where(AiReportEpisode.device_id==device_id)
        db.execute(delete(AiReportInference).where(AiReportInference.episode_id.in_(episodes)))
        db.execute(delete(Event).where(Event.device_id == device_id))
        db.execute(delete(AiReportEpisode).where(AiReportEpisode.device_id == device_id))
        db.execute(delete(OperationalRecord).where(OperationalRecord.namespace=='report_cursor',OperationalRecord.key==device_id))
    # Reports are a view of immutable observations. Clearing reports must not
    # destroy snapshots referenced by pending/labeled dataset captures.
    return {"ok": True}

