"""Raw JCS + chỉ mục SQLite; ghi file bền trước ACK, retry phục hồi file mồ côi."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import rfc8785
from fastapi import HTTPException
from sqlalchemy import select
from app.core.config import get_settings
from app.db.models import RawBatchRecord


def reconcile_raw(db, session, timed_out=False):
    if not session.final_summary_json:
        return
    summary=json.loads(session.final_summary_json)
    if not summary["raw_recording_enabled"]:
        return
    rows=db.scalars(select(RawBatchRecord).where(RawBatchRecord.session_id==session.session_id)).all()
    total=summary["total_generated_batches"]
    ranges=summary["dropped_batch_ranges"]
    reasons=[]
    if summary["dropped_batches"]: reasons.append("RAW_DROPPED_BATCHES")
    if summary["loss_ranges_truncated"]: reasons.append("RAW_LOSS_RANGES_TRUNCATED")
    if any(r.batch_id>=total or r.end_ms>summary["cutoff_timestamp_ms"] for r in rows): reasons.append("RAW_TIMELINE_CONFLICT")
    if any(any(g["first"]<=r.batch_id<=g["last"] for g in ranges) for r in rows): reasons.append("RAW_DROPPED_RANGE_CONFLICT")
    known_drop=sum(g["last"]-g["first"]+1 for g in ranges)
    accounted=len(rows)+known_drop == total and not summary["loss_ranges_truncated"]
    if not accounted: reasons.append("RAW_MISSING_BATCHES")
    missing={k:sum(json.loads(r.missing_json)[k] for r in rows) for k in ("ppg","imu","gsr")}
    if any(missing.values()) or any(summary["missing_samples"].values()): reasons.append("RAW_MISSING_SAMPLES")
    if not known_drop and accounted:
        counts={k:sum(json.loads(r.counts_json)[k] for r in rows) for k in missing}
        if counts != summary["slot_counts"] or missing != summary["missing_samples"]: reasons.append("RAW_SUMMARY_CONFLICT")
    elif any(missing[k]>summary["missing_samples"][k] for k in missing): reasons.append("RAW_SUMMARY_CONFLICT")
    if timed_out and not accounted: reasons.append("DRAIN_TIMEOUT")
    session.recording_complete=not reasons
    session.incomplete_reasons_json=json.dumps(reasons)
    if accounted or timed_out:
        session.state,session.active="STOPPED",False


def store_raw_batch(db, batch, session):
    value=batch.model_dump(mode="json")
    canonical=rfc8785.dumps(value)
    digest=hashlib.sha256(canonical).hexdigest()
    existing=db.get(RawBatchRecord,(batch.session_id,batch.batch_id))
    root=Path(get_settings().raw_storage_dir).resolve()
    path=(root/batch.data_origin/batch.session_id/batch.device_id/"batches"/f"{batch.batch_id}.json").resolve()
    if not path.is_relative_to(root): raise HTTPException(422,"RAW_PATH_INVALID")
    if existing:
        if existing.digest != digest: raise HTTPException(409,"RAW_BATCH_CONFLICT")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise HTTPException(503,"RAW_STORAGE_INCONSISTENT")
        return path,True
    if session.state not in {"RECORDING","STOPPING"} or session.started_at is None:
        raise HTTPException(409,"SESSION_NOT_ACCEPTING")
    profile=json.loads(session.acquisition_profile_json)
    streams={"ppg":(batch.ppg,batch.ppg.red),"imu":(batch.imu,batch.imu.ax),"gsr":(batch.gsr,batch.gsr.adc)}
    if batch.start_timestamp_ms != batch.batch_id*1000: raise HTTPException(422,"RAW_BATCH_TIMELINE_INVALID")
    durations=[]
    for name,(stream,values) in streams.items():
        if stream.sample_rate_hz != profile[name+"_hz"]: raise HTTPException(422,"RAW_PROFILE_MISMATCH")
        durations.append(len(values)*1000/stream.sample_rate_hz)
    duration=durations[0]
    if duration>1000 or duration<=0 or any(d!=duration for d in durations) or duration!=int(duration):
        raise HTTPException(422,"RAW_DURATION_MISMATCH")
    if duration<1000 and session.state!="STOPPING": raise HTTPException(409,"RAW_PARTIAL_REQUIRES_STOP")
    end=batch.start_timestamp_ms+duration
    if session.cutoff_timestamp_ms is not None and (end>session.cutoff_timestamp_ms or
        (duration<1000 and end!=session.cutoff_timestamp_ms)): raise HTTPException(422,"RAW_CUTOFF_MISMATCH")
    counts={name:len(values) for name,(_,values) in streams.items()}
    missing={name:sum(v is None for v in values) for name,(_,values) in streams.items()}
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest()!=digest: raise HTTPException(409,"RAW_FILE_CONFLICT")
    else:
        fd, temporary=tempfile.mkstemp(prefix=".raw-",dir=path.parent)
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(canonical); f.flush(); os.fsync(f.fileno())
            os.replace(temporary,path)
            if os.name!="nt":
                directory=os.open(path.parent,os.O_RDONLY)
                try: os.fsync(directory)
                finally: os.close(directory)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
    db.add(RawBatchRecord(session_id=batch.session_id,batch_id=batch.batch_id,device_id=batch.device_id,
        digest=digest,canonical_json=canonical.decode(),start_ms=batch.start_timestamp_ms,end_ms=end,
        counts_json=json.dumps(counts),missing_json=json.dumps(missing)))
    db.flush()
    reconcile_raw(db,session)
    return path,False
