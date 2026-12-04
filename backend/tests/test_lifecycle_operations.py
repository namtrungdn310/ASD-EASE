import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from app.db.database import SessionLocal
from app.db.models import CaptureRun
from app.main import app
from app.schemas.ingestion import InboundTelemetry
from app.schemas.control import AiResetAck
from app.services.operational_store import read_record
from app.services.operational_store import write_record
from app.services.telemetry_service import persist_telemetry
from conftest import OP_HEADERS, start_recording
from test_lifecycle_v3 import frame
from test_ai_reports import store
from test_mqtt_ingestion_path import synchronize_device
from test_lifecycle import stop_ack,get_session


def test_wearer_operation_is_ack_bound_and_does_not_reclose_new_run(client,monkeypatch):
    runtime=app.state.mqtt
    monkeypatch.setattr(runtime,'connected',True)
    monkeypatch.setattr(runtime,'client',Mock(publish=Mock(return_value=SimpleNamespace(rc=0))))
    synchronize_device(runtime)
    with SessionLocal() as db:
        value=frame()|{'device_id':'ESP-001'}
        persist_telemetry(db,InboundTelemetry.model_validate(value).telemetry(),boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
    url='/api/v1/devices/ESP-001/ai-reset'
    body={'reset_kind':'NEW_SUBJECT','subject_id':'PERSON-B'}
    response=client.post(url,headers=OP_HEADERS,json=body)
    assert response.status_code==200,response.text
    op=response.json();assert op['status']=='PENDING'
    assert client.post(url,headers=OP_HEADERS,json=body).json()['command_id']==op['command_id']
    assert client.post(url,headers=OP_HEADERS,json=body|{'subject_id':'PERSON-C'}).status_code==409
    pending=runtime.ai_resets['ESP-001']
    with SessionLocal() as db:assert not read_record(db,'wearer_binding','ESP-001',{})
    ack=AiResetAck.model_validate({k:pending[k] for k in ('control_version','device_id','data_origin','boot_id','connection_id','request_id','command_id','reset_kind')}|
        {'message_type':'AI_RESET_ACK','result':'APPLIED','measurement_id':'2'})
    identity=app.state.registry.identity('ESP-001','DEVICE')
    runtime.ai_reset_ack(identity,ack)
    with SessionLocal() as db:
        assert db.query(CaptureRun).one().state=='READY'
        assert read_record(db,'wearer_binding','ESP-001')['subject_id']=='PERSON-B'
        value=frame(71000,state='WAITING',measurement='2')|{'device_id':'ESP-001'}
        persist_telemetry(db,InboundTelemetry.model_validate(value).telemetry(),boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==0
        value=frame(140000,sequence=8,measurement='2')|{'device_id':'ESP-001'}
        persist_telemetry(db,InboundTelemetry.model_validate(value).telemetry(),boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
        run=db.query(CaptureRun).filter(CaptureRun.state=='OPEN').one()
        assert json.loads(run.metadata_json)['wearer_subject_id']=='PERSON-B'
    runtime.ai_reset_ack(identity,ack)
    with SessionLocal() as db:assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==1


def test_manual_reconnection_requires_new_ack_and_full_initial_calibration(client,monkeypatch):
    runtime=app.state.mqtt
    synchronize_device(runtime)
    monkeypatch.setattr(runtime,'publish',lambda *args:True)
    def ingest(at,measurement='1',state='READY'):
        value=frame(at,measurement=measurement,state=state)|{'device_id':'ESP-001'}
        value['inference']['lifecycle']['reset_reason']='OPERATOR'
        with SessionLocal() as db:
            persist_telemetry(db,InboundTelemetry.model_validate(value).telemetry(),boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
    ingest(70000)
    url='/api/v1/devices/ESP-001/ai-reset'
    body={'restart_capture':True,'monitoring_id':'connection-1'}
    response=client.post(url,headers=OP_HEADERS,json=body)
    assert response.status_code==200,response.text
    assert client.post(url,headers=OP_HEADERS,json=body).json()['command_id']==response.json()['command_id']
    assert client.post(url,headers=OP_HEADERS,json=body|{'monitoring_id':'connection-2'}).status_code==409
    ingest(71000)  # Old READY packets continue while the command travels to ESP.
    with SessionLocal() as db:
        gate=read_record(db,'capture_calibration_gate','ESP-001')
        assert gate['initial_complete'] is False
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==0
        assert json.loads(db.query(CaptureRun).one().metadata_json)['completion_reason']=='MONITOR_RESTART'
    pending=runtime.ai_resets['ESP-001']
    ack=AiResetAck.model_validate({k:pending[k] for k in ('control_version','device_id','data_origin','boot_id','connection_id','request_id','command_id','reset_kind')}|
        {'message_type':'AI_RESET_ACK','result':'APPLIED','measurement_id':'2'})
    runtime.ai_reset_ack(app.state.registry.identity('ESP-001','DEVICE'),ack)
    ingest(72000)  # Late old packet after ACK must not open the gate either.
    ingest(73000,measurement='2',state='WAITING')
    warming=frame(113000,measurement='2',state='WARMING')|{'device_id':'ESP-001'}
    warming['prediction']['state']='CALIBRATING'
    warming['inference']['lifecycle'].update(window_seconds=40,next_inference_ms=20000,reset_reason='OPERATOR')
    with SessionLocal() as db:
        persist_telemetry(db,InboundTelemetry.model_validate(warming).telemetry(),boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
        assert read_record(db,'capture_calibration_gate','ESP-001')['initial_complete'] is False
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==0
    ingest(133000,measurement='2')
    with SessionLocal() as db:
        assert read_record(db,'capture_calibration_gate','ESP-001')['initial_complete'] is True
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==1
        assert not read_record(db,'wearer_binding','ESP-001',{})
    status=client.get(url+'/'+pending['command_id'],headers=OP_HEADERS).json()
    assert status['measurement_id']=='2' and status['status']=='APPLIED'


@pytest.mark.parametrize('terminal',['DISPATCH_FAILED','TIMED_OUT'])
def test_failed_monitoring_reset_cannot_reuse_old_ready_measurement(client,monkeypatch,terminal):
    runtime=app.state.mqtt
    synchronize_device(runtime)
    monkeypatch.setattr(runtime,'publish',lambda *args:terminal!='DISPATCH_FAILED')
    def ingest(at):
        with SessionLocal() as db:
            p=InboundTelemetry.model_validate(frame(at)|{'device_id':'ESP-001'}).telemetry()
            persist_telemetry(db,p,boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
    ingest(70000)
    runtime.request_ai_reset(app.state.registry.identity('ESP-001','DEVICE'),restart_capture=True,monitoring_id='attempt')
    operation=runtime.ai_resets['ESP-001']
    if terminal=='TIMED_OUT':
        operation['_deadline']=0
        runtime.ai_reset_status('ESP-001',operation['command_id'])
    ingest(71000)
    with SessionLocal() as db:
        assert read_record(db,'measurement_operation','ESP-001')['status']==terminal
        assert read_record(db,'capture_calibration_gate','ESP-001')['initial_complete'] is False
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==0


def test_initial_intervals_are_atomic_idempotent_and_exclude_cross_label_windows(client):
    with SessionLocal() as db:
        for i in range(130):store(db,i*1000)
        db.commit();capture=db.query(CaptureRun).one().capture_id
    url=f'/api/v1/dataset/captures/{capture}'
    client.post(url+'/close',headers=OP_HEADERS)
    body={'subject_id':'PERSON-A','label':0,'context':'rest','intervals':[
        {'start_ms':0,'end_ms':60000,'label':0,'context':'rest'},
        {'start_ms':60000,'end_ms':129001,'label':1,'context':'stress_mild'}]}
    for _ in range(2):
        response=client.post(url+'/label',headers=OP_HEADERS,json=body)
        assert response.status_code==200,response.text
    assert len(client.get(url+'/annotations',headers=OP_HEADERS).json()['revisions'])==2
    summary=client.get('/api/v1/dataset/captures/summary',headers=OP_HEADERS).json()
    assert summary['previous_batch']['label'] is None
    assert response.json()['window_count']==3


def test_expired_wearer_intent_never_blocks_capture_after_restart_without_an_api_poll(client,monkeypatch):
    now=time.time()
    monkeypatch.setattr('app.services.capture_runs.time.time',lambda:now)
    with SessionLocal() as db:
        first=InboundTelemetry.model_validate(frame()|{'device_id':'ESP-001'}).telemetry()
        persist_telemetry(db,first,boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
        write_record(db,'measurement_operation','ESP-001',{'status':'PENDING','reset_kind':'NEW_SUBJECT',
            'boot_id':'BOOT-UNIT','previous_measurement_id':'1','expires_at_epoch':now+30})
        db.commit()
        next_frame=InboundTelemetry.model_validate(frame(71000,state='WAITING',measurement='2')|{'device_id':'ESP-001'}).telemetry()
        persist_telemetry(db,next_frame,boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==0
        monkeypatch.setattr('app.services.capture_runs.time.time',lambda:now+31)
        last=InboundTelemetry.model_validate(frame(140000,sequence=8,measurement='2')|{'device_id':'ESP-001'}).telemetry()
        persist_telemetry(db,last,boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
        run=db.query(CaptureRun).filter(CaptureRun.state=='OPEN').one()
        assert json.loads(run.metadata_json)['wearer_subject_id'] is None
        assert not read_record(db,'wearer_binding','ESP-001',{})


@pytest.mark.parametrize('terminal',['DISPATCH_FAILED','TIMED_OUT'])
def test_failed_wearer_intent_has_a_durable_terminal_status(client,monkeypatch,terminal):
    runtime=app.state.mqtt
    synchronize_device(runtime)
    monkeypatch.setattr(runtime,'publish',lambda *args:terminal!='DISPATCH_FAILED')
    with SessionLocal() as db:
        p=InboundTelemetry.model_validate(frame()|{'device_id':'ESP-001'}).telemetry()
        persist_telemetry(db,p,boot_id='BOOT-UNIT',connection_id='CONN-UNIT')
    identity=app.state.registry.identity('ESP-001','DEVICE')
    runtime.request_ai_reset(identity,'NEW_SUBJECT','PERSON-B')
    operation=runtime.ai_resets['ESP-001']
    if terminal=='TIMED_OUT':
        operation['_deadline']=0
        assert runtime.ai_reset_status('ESP-001',operation['command_id'])['status']==terminal
    with SessionLocal() as db:
        assert read_record(db,'measurement_operation','ESP-001')['status']==terminal
        assert not read_record(db,'wearer_binding','ESP-001',{})


def test_invalid_initial_intervals_roll_back_initial_label(client):
    with SessionLocal() as db:
        store(db,0);store(db,1000);db.commit();capture=db.query(CaptureRun).one().capture_id
    url=f'/api/v1/dataset/captures/{capture}'
    client.post(url+'/close',headers=OP_HEADERS)
    response=client.post(url+'/label',headers=OP_HEADERS,json={'subject_id':'A','label':0,'context':'rest',
        'intervals':[{'start_ms':0,'end_ms':2000,'label':0,'context':'rest'}]})
    assert response.status_code==422
    assert client.get(url,headers=OP_HEADERS).json()['state']=='READY'
    assert client.get(url+'/annotations',headers=OP_HEADERS).json()['revisions']==[]


def test_actual_cpp_raw_blocks_pass_http_durable_retry_and_stop_reconciliation(client):
    # These packets are emitted and checked against C++ in the firmware CI job.
    # Backend CI has no PlatformIO dependencies and still exercises real HTTP/DB.
    packets=json.loads((Path(__file__).resolve().parents[2]/'docs/contracts/raw_native_examples.json').read_text())
    start_recording(client,'RAW-NATIVE')
    first=client.post('/api/v1/raw-batch',json=packets[0]);assert first.status_code==202,first.text
    assert client.post('/api/v1/raw-batch',json=packets[0]).json()['duplicate'] is True
    # A partial batch waits for STOP/cutoff; it must not be silently stretched.
    assert client.post('/api/v1/raw-batch',json=packets[1]).status_code==409
    # Helper uses a fixed default session; build the same command/ACK for RAW-NATIVE.
    from conftest import sync_payload
    stop=client.post('/api/v1/sessions/stop',headers=OP_HEADERS,json={'session_id':'RAW-NATIVE'})
    assert stop.status_code==202
    command=client.post('/api/v1/devices/sync',json=sync_payload(request='REQ-RAW-STOP',actual_state='RECORDING',session_id='RAW-NATIVE')).json()['pending_command']
    ack={k:command[k] for k in ('control_version','device_id','data_origin','boot_id','connection_id','request_id','command_id','generation','session_id','action')}
    ack.update(message_type='ACK',result='STOPPED',timestamp_ms=1200,reason=None,final_summary=packets[-1])
    assert client.post('/api/v1/devices/ack',json=ack).status_code==200
    second=client.post('/api/v1/raw-batch',json=packets[1]);assert second.status_code==202,second.text
    session=next(r for r in client.get('/api/v1/sessions',headers=OP_HEADERS).json() if r['session_id']=='RAW-NATIVE')
    assert session['state']=='STOPPED' and session['recording_complete'] is True
    assert session['incomplete_reasons']==[]
