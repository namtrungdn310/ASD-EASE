"""Durable wearer boundary; a label edit never changes the current wearer."""
from sqlalchemy import select
from app.db.models import CaptureRun, TelemetryHistory
from app.services.operational_store import read_record, write_record
from app.services.transactions import write_transaction
from fastapi import HTTPException
import json
import uuid


def prepare_reset(session_factory, device_id, operation):
    with session_factory() as db:
        with write_transaction(db):
            latest=db.scalar(select(TelemetryHistory).where(TelemetryHistory.device_id==device_id)
                             .order_by(TelemetryHistory.id.desc()).limit(1))
            life=(json.loads(latest.payload_json).get('inference') or {}).get('lifecycle') if latest else None
            if not life or life.get('version')!=3 or latest.boot_id!=operation['boot_id']:
                raise HTTPException(409,'MEASUREMENT_PROTOCOL_REQUIRED')
            operation['previous_measurement_id']=life['measurement_id']
            write_record(db,'measurement_operation',device_id,operation)
            if operation.get('restart_capture'):
                from app.services.capture_gate import GATE_NAMESPACE
                gate=read_record(db,GATE_NAMESPACE,device_id,{})
                gate.update(initial_complete=False,completed_at_boot_ms=None,episode_id=uuid.uuid4().hex,
                            measurement_id=life['measurement_id'],awaiting_measurement_id=life['measurement_id'],
                            scope=[latest.boot_id,latest.firmware_version,latest.model_version,
                                   json.loads(latest.payload_json)['inference']['feature_version']])
                write_record(db,GATE_NAMESPACE,device_id,gate)
                runs=db.scalars(select(CaptureRun).where(CaptureRun.device_id==device_id,CaptureRun.state=='OPEN')).all()
                for run in runs:
                    run.state='READY'
                    run.metadata_json=json.dumps({**json.loads(run.metadata_json),'completion_reason':'MONITOR_RESTART'})


def finish_failed_reset(session_factory, device_id, operation):
    """Close only this intent; a late timeout must not replace a newer operation."""
    with session_factory() as db:
        with write_transaction(db):
            stored=read_record(db,'measurement_operation',device_id,{})
            if stored.get('command_id')==operation['command_id'] and stored.get('status')=='PENDING':
                write_record(db,'measurement_operation',device_id,{**stored,'status':operation['status']})


def apply_reset(session_factory, device_id, operation, measurement_id):
    with session_factory() as db:
        with write_transaction(db):
            stored=read_record(db,'measurement_operation',device_id,{})
            if stored.get('command_id')!=operation['command_id']:
                raise HTTPException(409,'MEASUREMENT_OPERATION_CONFLICT')
            if stored.get('status')=='APPLIED':
                if stored.get('measurement_id')!=measurement_id:raise HTTPException(409,'MEASUREMENT_OPERATION_CONFLICT')
                return
            if measurement_id==stored.get('previous_measurement_id'):
                raise HTTPException(409,'MEASUREMENT_NOT_RESET')
            if operation.get('reset_kind')=='NEW_SUBJECT':
                runs=db.scalars(select(CaptureRun).where(CaptureRun.device_id==device_id,CaptureRun.state=='OPEN')).all()
                for run in runs:run.state='READY'
                write_record(db,'wearer_binding',device_id,{
                    'subject_id':operation['subject_id'],'boot_id':operation['boot_id'],
                    'measurement_id':measurement_id,'command_id':operation['command_id']})
            if operation.get('restart_capture'):
                from app.services.capture_gate import GATE_NAMESPACE
                gate=read_record(db,GATE_NAMESPACE,device_id,{})
                gate.update(initial_complete=False,completed_at_boot_ms=None,measurement_id=measurement_id)
                gate['awaiting_measurement_id']=stored['previous_measurement_id']
                write_record(db,GATE_NAMESPACE,device_id,gate)
            write_record(db,'measurement_operation',device_id,{**stored,'status':'APPLIED','measurement_id':measurement_id})


def capture_binding(db, device_id, boot_id, measurement_id):
    binding=read_record(db,'wearer_binding',device_id,{})
    return binding if (binding.get('boot_id'),binding.get('measurement_id'))==(boot_id,measurement_id) else {}
