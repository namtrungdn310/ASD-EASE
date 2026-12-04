"""Bộ trao đổi snapshot có nhãn, giữ hash và mã lượt giữa các máy."""
import hashlib
import json
import math
import rfc8785
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import select
from app.db.models import CaptureRun, OperationalRecord
from app.services.capture_runs import describe, run_samples, MAX_CAPTURE_SAMPLES
from app.services.operational_store import read_record, write_record
from app.schemas.ingestion import Quality
from app.schemas.quality import MetricQuality
from pydantic import ValidationError

class PortableCapture(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    format: str = 'asd-labeled-snapshots-v1'
    capture_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    subject_id: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
    label: StrictInt = Field(ge=0, le=1)
    context: str
    metadata: dict
    samples: list[dict] = Field(min_length=1,max_length=MAX_CAPTURE_SAMPLES)
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')

def checksum(value):
    return hashlib.sha256(rfc8785.dumps({k:v for k,v in value.items() if k!='sha256'})).hexdigest()

def export_capture(db, run):
    label=json.loads(run.result_json)
    value={'format':'asd-labeled-snapshots-v1','capture_id':run.capture_id,
           **{k:label[k] for k in ('subject_id','label','context')},
           'metadata':describe(run),'samples':run_samples(db,run)}
    revisions=read_record(db,'capture_annotations',run.capture_id,[])
    if revisions:
        value['metadata']['annotation_revisions']=revisions
        # Mixed/reviewed labels must not be silently consumed as the initial
        # single-label record by a v1 importer/training script.
        value['format']='asd-labeled-snapshots-v2'
        value['subject_id']=revisions[-1]['subject_id']
    value['sha256']=checksum(value)
    return value

def import_capture(db, value):
    value=PortableCapture.model_validate(value).model_dump()
    try:
        valid_checksum = value['sha256'] == checksum(value)
    except (ValueError, OverflowError, TypeError):
        valid_checksum = False
    if value['format'] not in {'asd-labeled-snapshots-v1','asd-labeled-snapshots-v2'} or not valid_checksum:
        raise HTTPException(422,'CAPTURE_CHECKSUM_MISMATCH')
    if {'rest':0,'active':0,'stress_mild':1,'stress_high':1}.get(value['context'])!=value['label']:
        raise HTTPException(422,'LABEL_CONTEXT_MISMATCH')
    if value['metadata'].get('data_origin')!='DEVICE': raise HTTPException(422,'CAPTURE_ORIGIN_INVALID')
    previous=-1
    allowed={'timestamp_ms','hr_bpm','gsr_raw','gsr_delta','ax','ay','az','gx','gy','gz','signal_quality'}
    for sample in value['samples']:
        ts=sample.get('timestamp_ms')
        if type(ts) is not int or ts<=previous or ts>2**53-1 or set(sample)-allowed:
            raise HTTPException(422,'CAPTURE_SAMPLE_INVALID')
        previous=ts
        for key in allowed-{'timestamp_ms','signal_quality'}:
            item=sample.get(key)
            if item is not None and (type(item) not in (int,float) or not math.isfinite(item)):
                raise HTTPException(422,'CAPTURE_SAMPLE_INVALID')
        adc, hr = sample.get('gsr_raw'), sample.get('hr_bpm')
        if (adc is not None and (type(adc) is not int or not 0 <= adc <= 4095)) or (
                hr is not None and not 20 <= hr <= 240):
            raise HTTPException(422, 'CAPTURE_SAMPLE_INVALID')
        quality = sample.get('signal_quality')
        if quality is not None:
            try:
                schema = MetricQuality if isinstance(quality, dict) and 'method' in quality else Quality
                schema.model_validate(quality)
            except ValidationError:
                raise HTTPException(422, 'CAPTURE_SAMPLE_INVALID') from None
    if value['format']=='asd-labeled-snapshots-v2':
        from app.schemas.capture_annotation import AnnotationRevision
        revisions=value['metadata'].get('annotation_revisions')
        if not isinstance(revisions,list) or not 1<=len(revisions)<=1000:
            raise HTTPException(422,'CAPTURE_ANNOTATION_INVALID')
        for index,revision in enumerate(revisions):
            try:
                validated=AnnotationRevision.model_validate({k:revision[k] for k in
                    ('subject_id','intervals','source','reason')}|{'expected_revision':index})
                if revision['revision']!=index+1:raise ValueError()
                last=value['samples'][0]['timestamp_ms']
                for interval in validated.intervals:
                    if not last<=interval.start_ms<interval.end_ms<=previous+1:raise ValueError()
                    if {'rest':0,'active':0,'stress_mild':1,'stress_high':1}.get(interval.context)!=interval.label:raise ValueError()
                    last=interval.end_ms
            except (ValidationError,KeyError,TypeError,ValueError):
                raise HTTPException(422,'CAPTURE_ANNOTATION_INVALID') from None
    own=db.scalar(select(CaptureRun).where(CaptureRun.capture_id==value['capture_id']))
    old=export_capture(db,own) if own and own.state=='LABELED' else read_record(db,'capture_import',value['capture_id'])
    if own and own.state!='LABELED': raise HTTPException(409,'CAPTURE_ID_CONFLICT')
    if old and old['sha256']!=value['sha256']: raise HTTPException(409,'CAPTURE_ID_CONFLICT')
    if not old: write_record(db,'capture_import',value['capture_id'],value)
    return {'imported':not bool(old),'duplicate':bool(old),'capture_id':value['capture_id']}

def imported_captures(db):
    rows=db.scalars(select(OperationalRecord).where(OperationalRecord.namespace=='capture_import')).all()
    return [json.loads(row.payload_json) for row in rows]
