from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.db.models import Device, Event, TelemetryHistory
from app.schemas.telemetry import Telemetry
from fastapi import HTTPException
import hashlib
import json
from app.services.async_work import owned_worker
from app.db.models import Session as RecordingSession, TelemetryCursor
from app.services.transactions import write_transaction


def _persist_incoming(db, payload, identity, live):
    from app.services.session_service import ensure_device
    if (payload.device_id, payload.data_origin) != (identity.device_id, identity.data_origin):
        raise HTTPException(403, "IDENTITY_MISMATCH")
    wire = payload.model_dump(mode="json")
    if payload.schema_version!='1.3': wire.pop('inference',None)
    # Chuẩn hoá các trường đo số về float; không dùng hàm này cho JCS/raw.
    measured = payload.telemetry().model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(measured, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    scope = f"{identity.device_id}:{'session' if payload.session_id else 'boot'}:{payload.session_id or live.boot_id}"
    with write_transaction(db):
        device = ensure_device(db, identity)
        if (device.boot_id, device.connection_id) != (live.boot_id, live.connection_id):
            raise HTTPException(409, "BOOT_MISMATCH")
        if payload.session_id:
            row = db.get(RecordingSession, payload.session_id)
            if not row:
                raise HTTPException(404, "SESSION_NOT_FOUND")
            if (row.device_id, row.data_origin, row.boot_id) != (identity.device_id, identity.data_origin, live.boot_id):
                raise HTTPException(403, "IDENTITY_MISMATCH")
            if row.state not in {"RECORDING", "STOPPING"} or row.started_at is None:
                raise HTTPException(409, "SESSION_NOT_ACCEPTING")
            if row.cutoff_timestamp_ms is not None and payload.timestamp_ms >= row.cutoff_timestamp_ms:
                raise HTTPException(409, "SESSION_NOT_ACCEPTING")
        elif device.actual_state == "RECORDING":
            raise HTTPException(409, "SESSION_REQUIRED_WHILE_RECORDING")
        cursor = db.get(TelemetryCursor, scope)
        if cursor and payload.timestamp_ms <= cursor.timestamp_ms:
            if payload.timestamp_ms == cursor.timestamp_ms and cursor.digest == digest:
                return {"accepted": True, "duplicate": True}
            raise HTTPException(409, "TELEMETRY_CONFLICT_OR_STALE")
        if cursor:
            cursor.timestamp_ms, cursor.digest = payload.timestamp_ms, digest
        else:
            db.add(TelemetryCursor(identity=scope, timestamp_ms=payload.timestamp_ms, digest=digest))
        telemetry = payload.telemetry()
        persist_telemetry(db, telemetry, commit=False, boot_id=live.boot_id, connection_id=live.connection_id)
    return wire, telemetry


async def receive_telemetry(db, payload, identity, runtime):
    from app.services.websocket_manager import manager
    from app.services.teacher_alert_service import teacher_alert_manager
    live = runtime.is_live(identity.device_id)
    if not live:
        raise HTTPException(409, "DEVICE_NOT_SYNCHRONIZED")
    bind = db.get_bind()
    def persist():
        # Session/transaction ownership stays entirely in this worker.
        with Session(bind=bind, expire_on_commit=False) as worker_db:
            return _persist_incoming(worker_db, payload, identity, live)
    result = await owned_worker(persist)
    if isinstance(result, dict):
        return result  # duplicate is not another live frame or alert
    wire, telemetry = result
    await manager.broadcast(wire)
    teacher_alert_manager.enqueue(telemetry, live.boot_id)
    return {"accepted": True, "duplicate": False}


def persist_telemetry(db: Session, telemetry: Telemetry, commit=True, *, boot_id=None, connection_id=None) -> None:
    device = db.get(Device, telemetry.device_id)
    if device is None:
        device = Device(
            device_id=telemetry.device_id,
            firmware_version=telemetry.firmware_version,
            data_origin=telemetry.data_origin.value,
        )
        db.add(device)
    device.last_seen_at = datetime.now(timezone.utc)
    device.last_telemetry_at = device.last_seen_at
    device.firmware_version = telemetry.firmware_version
    device.data_origin = telemetry.data_origin.value
    stream_scope=[telemetry.device_id,telemetry.data_origin.value,telemetry.session_id,boot_id]
    life=getattr(getattr(telemetry,'inference',None),'lifecycle',None)
    if life is not None and life.version==3:
        stream_scope.extend([life.measurement_id,telemetry.firmware_version,telemetry.model_version,
            telemetry.schema_version,telemetry.inference.feature_version,telemetry.inference.policy_version])
    stream_key = hashlib.sha256(json.dumps(
        stream_scope,
        separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    snapshot = TelemetryHistory(
        device_id=telemetry.device_id, session_id=telemetry.session_id,
        boot_id=boot_id, connection_id=connection_id, stream_key=stream_key,
        data_origin=telemetry.data_origin.value, timestamp_ms=telemetry.timestamp_ms,
        received_at=device.last_seen_at, firmware_version=telemetry.firmware_version,
        model_version=telemetry.model_version, schema_version=telemetry.schema_version,
        payload_json=json.dumps(telemetry.model_dump(mode="json"), separators=(",", ":"), allow_nan=False),
    )
    db.add(snapshot)
    db.flush()  # Cùng transaction với cursor; không tạo commit thứ hai trên đường live.
    from app.services.capture_runs import observe_capture
    observe_capture(db, snapshot, telemetry)
    # NORMAL/CALIBRATING ngắt nhóm cảnh báo thay vì bị bỏ qua giữa hai ATTENTION.
    db.add(Event(
        device_id=telemetry.device_id, session_id=telemetry.session_id,
        state=telemetry.prediction.state.value, probability=telemetry.prediction.probability,
        timestamp_ms=telemetry.timestamp_ms, created_at=device.last_seen_at, snapshot_id=snapshot.id,
    ))
    if commit:
        db.commit()
