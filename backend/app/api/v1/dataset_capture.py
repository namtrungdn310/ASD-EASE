"""Thu/gán nhãn bền trên backend; browser không phải nguồn số đo chính."""
import json
from typing import Literal
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.security import operator_auth
from app.db.database import get_db
from app.db.models import CaptureRun
from app.db.models import OperationalRecord
from app.core.wire import read_json, validate
from starlette.concurrency import run_in_threadpool
from app.services.capture_runs import MAX_PENDING_RUNS, describe, get_run, label_run, run_samples, revise_annotation
from app.services.operational_store import read_record
from app.services.transactions import write_transaction
from app.services.capture_bundle import PortableCapture, export_capture, import_capture, imported_captures
from app.schemas.capture_annotation import AnnotationRevision, LabelInterval

router = APIRouter(tags=["dataset capture"], dependencies=[Depends(operator_auth)])

@router.get('/dataset/captures/export')
def export(after_id: int = 0, include_imports: bool = True, db: Session = Depends(get_db)):
    rows=db.scalars(select(CaptureRun).where(CaptureRun.state=='LABELED',CaptureRun.id>after_id)
                    .order_by(CaptureRun.id).limit(10)).all()
    return {'format':'asd-capture-page-v1','items':[export_capture(db,r) for r in rows],
            'next_after_id':rows[-1].id if rows else None,
            'imports':imported_captures(db) if after_id==0 and include_imports else []}


@router.get('/dataset/captures/imported')
def imported(after_key: str = '', db: Session = Depends(get_db)):
    rows=db.scalars(select(OperationalRecord).where(OperationalRecord.namespace=='capture_import',
                   OperationalRecord.key>after_key).order_by(OperationalRecord.key).limit(10)).all()
    return {'items':[json.loads(row.payload_json) for row in rows],
            'next_after_key':rows[-1].key if rows else None}

@router.post('/dataset/captures/import')
async def import_portable(request: Request, db: Session = Depends(get_db)):
    value=validate(PortableCapture,await read_json(request,8_000_000)).model_dump()
    bind=db.get_bind()
    def persist():
        with Session(bind=bind,expire_on_commit=False) as worker:
            with write_transaction(worker):return import_capture(worker,value)
    return await run_in_threadpool(persist)

class CaptureLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    context: Literal["rest", "active", "stress_mild", "stress_high"]
    label: StrictInt = Field(ge=0,le=1)
    intervals: list[LabelInterval] | None=Field(default=None,min_length=1,max_length=100)
    subject_group_id: str | None=Field(default=None,min_length=1,max_length=64)
    create_subject: StrictBool=False


class SchoolGroup(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=2, max_length=80)


@router.get('/dataset/subjects')
def subjects(db: Session = Depends(get_db)):
    from app.services.subject_catalog import catalog
    return catalog(db)


@router.post('/dataset/subject-groups')
def create_school(body: SchoolGroup, db: Session = Depends(get_db)):
    from app.services.subject_catalog import add_school
    with write_transaction(db):
        return add_school(db, body.name)

@router.get("/dataset/captures/summary")
def summary(db: Session = Depends(get_db)):
    rows = db.execute(select(CaptureRun, OperationalRecord.payload_json).outerjoin(OperationalRecord,
        (OperationalRecord.namespace == 'capture_annotations') & (OperationalRecord.key == CaptureRun.capture_id))
        .where(CaptureRun.state == "LABELED").order_by(CaptureRun.id.desc())).all()
    results = []
    for run, annotations in rows:
        result = json.loads(run.result_json)
        revisions = json.loads(annotations) if annotations else []
        if revisions:
            latest = revisions[-1]
            labels = {part['label'] for part in latest['intervals']}
            contexts = {part['context'] for part in latest['intervals']}
            result.update(subject_id=latest['subject_id'], label=next(iter(labels)) if len(labels)==1 else None,
                          context=next(iter(contexts)) if len(contexts)==1 else None)
        results.append(result)
    return {"completed_batches": len(rows), "next_batch_number": max((run.id for run, _ in rows), default=0) + 1,
            "total_samples_before": sum(run.sample_count for run, _ in rows),
            "last_subject_id": results[0]["subject_id"] if results else None,
            "known_subject_ids": list(dict.fromkeys(r["subject_id"] for r in results)),
            "previous_batch": ({k: results[0][k] for k in ("batch_number", "duration_seconds", "sample_count", "label", "subject_id", "context")} if results else None)}

@router.get("/dataset/captures/pending")
def pending(device_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(CaptureRun).where(CaptureRun.device_id == device_id,
                       CaptureRun.state.in_(["OPEN", "READY", "PENDING_REVIEW"])).order_by(CaptureRun.id).limit(MAX_PENDING_RUNS + 1)).all()
    return {"items": [describe(row) for row in rows], "capacity_reached": sum(r.state in {"READY", "PENDING_REVIEW"} for r in rows) >= MAX_PENDING_RUNS}

@router.get("/dataset/captures/{capture_id}")
def detail(capture_id: str, db: Session = Depends(get_db)):
    run = get_run(db, capture_id)
    return {**describe(run), "samples": run_samples(db, run)}

@router.post("/dataset/captures/{capture_id}/close")
def close(capture_id: str, db: Session = Depends(get_db)):
    with write_transaction(db):
        run = get_run(db, capture_id)
        if run.state == "OPEN": run.state = "READY"
        result = describe(run)
    return result

@router.post("/dataset/captures/{capture_id}/label")
def label(capture_id: str, body: CaptureLabel, db: Session = Depends(get_db)):
    with write_transaction(db):
        run = get_run(db, capture_id)
        if body.create_subject:
            from app.services.subject_catalog import register_subject
            register_subject(db, body.subject_group_id, body.subject_id, capture_id)
        result = label_run(db, run, body.subject_id, body.label, body.context)
        if body.intervals:
            db.flush()  # autoflush=False: the initial annotation must be visible to revision validation.
            intervals=[part.model_dump() for part in body.intervals]
            history=read_record(db,'capture_annotations',capture_id,[])
            if len(history)>1:
                if history[1]['intervals']!=intervals or history[1]['subject_id']!=body.subject_id:
                    from fastapi import HTTPException
                    raise HTTPException(409,'CAPTURE_LABEL_CONFLICT')
            else:
                revise_annotation(db,run,body.subject_id,intervals,'operator_observation','Initial interval annotation',1)
            from app.services.capture_runs import annotated_windows
            result['window_count']=len(annotated_windows(run_samples(db,run),intervals))
            run.result_json=json.dumps(result,ensure_ascii=False,allow_nan=False)
    return result

@router.post("/dataset/captures/{capture_id}/dismiss")
def dismiss(capture_id: str, db: Session = Depends(get_db)):
    with write_transaction(db):
        run = get_run(db, capture_id)
        if run.state == "LABELED": return {"dismissed": False, "state": "LABELED"}
        run.state = "PENDING_REVIEW"
    return {"dismissed": True}


@router.get("/dataset/captures/{capture_id}/annotations")
def annotations(capture_id: str, db: Session = Depends(get_db)):
    get_run(db, capture_id)
    return {"revisions": read_record(db, "capture_annotations", capture_id, [])}


@router.post("/dataset/captures/{capture_id}/annotations")
def annotate(capture_id: str, body: AnnotationRevision, db: Session = Depends(get_db)):
    with write_transaction(db):
        return revise_annotation(db, get_run(db, capture_id), body.subject_id,
                                 [i.model_dump() for i in body.intervals], body.source,
                                 body.reason, body.expected_revision)
