"""Lượt thu bền từ snapshot đã nhận; không phụ thuộc dự đoán stress hoặc tab trình duyệt."""
import hashlib
import json
import uuid
import time
from itertools import islice
from datetime import datetime, timezone
from sqlalchemy import select, func
from fastapi import HTTPException
from app.db.models import CaptureRun, TelemetryHistory
from app.services.operational_store import read_record, write_record
from app.services.capture_gate import CAPTURE_POLICY, advance_gate, sample_is_eligible

MAX_CAPTURE_SAMPLES = 7200
MAX_PENDING_RUNS = 50
FEATURE_VERSION = "snapshot-time-windows-v2"


def observe_capture(db, snapshot, telemetry):
    if snapshot.data_origin != "DEVICE":
        return
    runs = db.scalars(select(CaptureRun).where(CaptureRun.device_id == snapshot.device_id,
                                              CaptureRun.state == "OPEN")).all()
    gate = advance_gate(db, snapshot, telemetry)
    life=getattr(getattr(telemetry,'inference',None),'lifecycle',None)
    operation=read_record(db,'measurement_operation',snapshot.device_id,{}) if life and life.version==3 else {}
    if (operation.get('status')=='PENDING' and operation.get('expires_at_epoch',0)>time.time() and
        (operation.get('reset_kind')=='NEW_SUBJECT' or operation.get('restart_capture')) and
        operation.get('boot_id')==snapshot.boot_id and
        (operation.get('restart_capture') or life.measurement_id!=operation.get('previous_measurement_id'))):
        for run in runs:run.state='READY'
        return  # History remains durable; bind a new capture only after the wearer's ACK transaction.
    active = None
    for run in runs:
        metadata=json.loads(run.metadata_json)
        if (run.stream_key != snapshot.stream_key or metadata.get('capture_policy') != CAPTURE_POLICY
                or metadata.get('wear_episode_id') != gate['episode_id']):
            run.state = "READY"
            # READY alone may also mean reboot, reset, or a stream change.
            # Only the firmware's expired grace boundary may open the label UI.
            same_device_boot = (metadata.get('boot_id') == snapshot.boot_id
                                and metadata.get('firmware_version') == snapshot.firmware_version
                                and metadata.get('model_version') == snapshot.model_version)
            grace_expired = (life and life.version == 3 and same_device_boot
                             and metadata.get('measurement_id') != life.measurement_id
                             and life.reset_reason in {'WEAR_LOST', 'HR_EXPIRED'})
            metadata['completion_reason'] = life.reset_reason if grace_expired else 'STREAM_CHANGED'
            run.metadata_json = json.dumps(metadata)
        else:
            active = run
    if not gate['initial_complete'] or not sample_is_eligible(telemetry):
        return  # Full telemetry/history remains durable outside the labeling run.
    if active is None:
        from app.services.measurement_operations import capture_binding
        life=getattr(getattr(telemetry,'inference',None),'lifecycle',None)
        binding=capture_binding(db,snapshot.device_id,snapshot.boot_id,life.measurement_id) if life and life.version==3 else {}
        count = db.scalar(select(func.count()).select_from(CaptureRun).where(
            CaptureRun.device_id == snapshot.device_id, CaptureRun.state.in_(["READY", "PENDING_REVIEW"])))
        if count >= MAX_PENDING_RUNS:
            return  # Snapshot vẫn trong history, API pending báo giới hạn, không xóa số đo.
        active = CaptureRun(capture_id=uuid.uuid4().hex, device_id=snapshot.device_id,
                            stream_key=snapshot.stream_key, start_history_id=snapshot.id,
                            end_history_id=snapshot.id, started_ms=snapshot.timestamp_ms,
                            ended_ms=snapshot.timestamp_ms, sample_count=0, state="OPEN",
                            metadata_json=json.dumps({"boot_id": snapshot.boot_id, "session_id": snapshot.session_id,
                                "data_origin": snapshot.data_origin, "firmware_version": snapshot.firmware_version,
                                "model_version": snapshot.model_version, "feature_version": FEATURE_VERSION,
                                "capture_policy": CAPTURE_POLICY, "wear_episode_id": gate['episode_id'],
                                "initial_calibration_confirmed_at_boot_ms": gate['completed_at_boot_ms'],
                                "measurement_id":getattr(life,'measurement_id',None),
                                "wearer_subject_id":binding.get('subject_id')}))
        db.add(active)
    active.end_history_id, active.ended_ms = snapshot.id, snapshot.timestamp_ms
    active.sample_count += 1
    # Missing HR alone does not reject GSR/IMU; lifecycle/contact controls pauses.
    active.no_contact_since_ms = None
    if active.sample_count >= MAX_CAPTURE_SAMPLES:
        active.state = "READY"


def get_run(db, capture_id, device_id=None):
    run = db.scalar(select(CaptureRun).where(CaptureRun.capture_id == capture_id))
    if run is None or (device_id is not None and run.device_id != device_id):
        raise HTTPException(404, "CAPTURE_NOT_FOUND")
    return run


def run_samples(db, run):
    query = select(TelemetryHistory).where(
        TelemetryHistory.stream_key == run.stream_key,
        TelemetryHistory.id.between(run.start_history_id, run.end_history_id))
    query = query.order_by(TelemetryHistory.timestamp_ms)
    if json.loads(run.metadata_json).get('capture_policy') == CAPTURE_POLICY:
        from app.schemas.ingestion import InboundTelemetry
        stream=db.scalars(query.execution_options(yield_per=500))
        # Grace gaps must not consume the 7,200 eligible-sample budget.
        rows=list(islice((row for row in stream if sample_is_eligible(InboundTelemetry.model_validate_json(row.payload_json).telemetry())),MAX_CAPTURE_SAMPLES+1))
    else:
        rows=db.scalars(query.limit(MAX_CAPTURE_SAMPLES+1)).all()
    if len(rows) != run.sample_count:
        raise HTTPException(409, "CAPTURE_HISTORY_INCOMPLETE")
    result = []
    for row in rows:
        t = json.loads(row.payload_json)
        movement = t["movement"]
        acc, gyr = movement.get("acceleration") or {}, movement.get("angular_velocity") or {}
        result.append({"timestamp_ms": t["timestamp_ms"], "hr_bpm": t["hr_bpm"],
                       "gsr_raw": t["gsr"]["raw"], "gsr_delta": t["gsr"]["delta"],
                       **{k: v.get(axis) for v, prefix in ((acc, "a"), (gyr, "g"))
                          for axis in "xyz" for k in [prefix + axis]},
                       "signal_quality": t["signal_quality"]})
    return result


def describe(run):
    return {"capture_id": run.capture_id, "batch_number": run.id, "device_id": run.device_id,
            "state": run.state, "sample_count": run.sample_count,
            "duration_seconds": (run.ended_ms - run.started_ms) / 1000,
            "start_ms": run.started_ms, "end_ms": run.ended_ms, **json.loads(run.metadata_json)}


def label_run(db, run, subject_id, label, context):
    expected = {"rest": 0, "active": 0, "stress_mild": 1, "stress_high": 1}
    if expected.get(context) != label:
        raise HTTPException(422, "LABEL_CONTEXT_MISMATCH")
    identity = {"subject_id": subject_id, "label": label, "context": context}
    if run.result_json:
        previous = json.loads(run.result_json)
        if any(previous[k] != v for k, v in identity.items()):
            raise HTTPException(409, "CAPTURE_LABEL_CONFLICT")
        return previous
    if run.state not in {"READY", "PENDING_REVIEW", "DISMISSED"}:
        raise HTTPException(409, "CAPTURE_NOT_READY")
    samples = run_samples(db, run)
    if not samples:
        raise HTTPException(409, "CAPTURE_EMPTY")
    windows = time_windows(samples)
    result = {**describe(run), **identity, "saved": True, "state": "LABELED",
              "window_count": len(windows), "storage": "backend_history",
              "sample_kind": "telemetry_snapshot",
              "raw_sha256": hashlib.sha256(json.dumps(samples, sort_keys=True, allow_nan=False).encode()).hexdigest()}
    revision = {"revision": 1, "subject_id": subject_id,
                "intervals": [{"start_ms": run.started_ms, "end_ms": run.ended_ms + 1,
                               "label": label, "context": context}],
                "source": "operator_observation", "reason": "Initial annotation",
                "confirmed_at": datetime.now(timezone.utc).isoformat()}
    write_record(db, "capture_annotations", run.capture_id, [revision])
    run.state, run.result_json = "LABELED", json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


def revise_annotation(db, run, subject_id, intervals, source, reason, expected_revision):
    """Append-only annotations; a stale editor cannot overwrite a newer review."""
    if run.state != "LABELED":
        raise HTTPException(409, "CAPTURE_NOT_LABELED")
    history = read_record(db, "capture_annotations", run.capture_id, [])
    current = history[-1]["revision"] if history else 0
    if len(history)>=1000:
        raise HTTPException(409,"ANNOTATION_REVISION_LIMIT")
    if expected_revision != current:
        raise HTTPException(409, "ANNOTATION_REVISION_CONFLICT")
    end = run.started_ms
    expected = {"rest": 0, "active": 0, "stress_mild": 1, "stress_high": 1}
    for part in intervals:
        if (not run.started_ms <= part["start_ms"] < part["end_ms"] <= run.ended_ms + 1
                or part["start_ms"] < end or expected.get(part["context"]) != part["label"]):
            raise HTTPException(422, "ANNOTATION_INTERVAL_INVALID")
        end = part["end_ms"]
    revision = {"revision": current + 1, "subject_id": subject_id, "intervals": intervals,
                "source": source, "reason": reason,
                "confirmed_at": datetime.now(timezone.utc).isoformat()}
    write_record(db, "capture_annotations", run.capture_id, [*history, revision])
    return revision


def annotated_windows(samples, intervals):
    # Never train a window spanning two labels or an unannotated gap.
    result = []
    for interval in intervals:
        part = [s for s in samples if interval["start_ms"] <= s["timestamp_ms"] < interval["end_ms"]]
        if not part:
            continue
        for window in time_windows(part):
            if window["end_ms"] <= interval["end_ms"]:
                result.append({**window, "label": interval["label"], "context": interval["context"]})
    return result


def time_windows(samples, window_ms=60000, step_ms=10000):
    """Cắt theo timestamp, giữ cửa sổ ngắn/đuôi kèm độ phủ thật, không nối qua gap."""
    first, last = samples[0]["timestamp_ms"], samples[-1]["timestamp_ms"]
    starts = list(range(first, max(first + 1, last - window_ms + 1), step_ms))
    tail = max(first, last - window_ms + 1)
    if tail not in starts:
        starts.append(tail)
    return [{"start_ms": start, "end_ms": start + window_ms,
             "samples": [s for s in samples if start <= s["timestamp_ms"] < start + window_ms]}
            for start in starts]
