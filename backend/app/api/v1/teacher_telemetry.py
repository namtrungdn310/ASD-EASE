"""Snapshot mới nhất dành cho giáo viên, tách khỏi hàng chờ cảnh báo."""
from datetime import datetime, timezone
import json
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.teacher_security import alert_principal, require_device
from app.db.database import get_db
from app.db.models import TelemetryHistory

router = APIRouter(tags=["teacher-live"])


@router.get("/teacher/telemetry")
def latest(response: Response, device_id: str = Query(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"),
           principal=Depends(alert_principal), db: Session = Depends(get_db)):
    require_device(principal, device_id)
    response.headers["Cache-Control"] = "no-store"
    row = db.scalar(select(TelemetryHistory).where(TelemetryHistory.device_id == device_id,
        TelemetryHistory.data_origin == "DEVICE").order_by(TelemetryHistory.id.desc()).limit(1))
    if row is None:return {"device_id":device_id,"fresh":False,"telemetry":None}
    received = row.received_at
    if received.tzinfo is None:received = received.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc)-received).total_seconds()
    fresh = 0 <= age <= 5
    return {"device_id":device_id,"fresh":fresh,"age_ms":max(0, int(age*1000)),"telemetry":json.loads(row.payload_json) if fresh else None}
