"""Fault tests for the active pipeline, not the removed per-sensor subscriber."""
import asyncio
import json
import time
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from sqlalchemy import event
from app.main import app
from app.db.database import SessionLocal, engine
from app.db.models import CaptureRun, TelemetryHistory
from app.schemas.control import AiResetAck
from app.services.capture_runs import annotated_windows
from app.services.telemetry_service import receive_telemetry
from app.services.websocket_manager import WebSocketManager
from conftest import OP_HEADERS
from test_ai_reports import store
from test_mqtt_ingestion_path import synchronize_device, device_payload
from app.schemas.ingestion import InboundTelemetry


@pytest.mark.asyncio
async def test_cancellation_joins_owned_transaction_before_shutdown():
    from app.services.async_work import owned_worker
    entered, release, closed = threading.Event(), threading.Event(), threading.Event()
    def write():
        entered.set()
        try:
            assert release.wait(3)
        finally:
            closed.set()
    task=asyncio.create_task(owned_worker(write))
    while not entered.is_set():await asyncio.sleep(.001)
    task.cancel()
    await asyncio.sleep(.01)
    assert not task.done() and not closed.is_set()
    task.cancel()  # A second shutdown/cancellation must not abandon the writer.
    await asyncio.sleep(.01)
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):await task
    assert closed.is_set()


def test_session_queries_are_scoped_bounded_and_control_uses_worker(client, monkeypatch):
    from app.api.v1 import sessions
    request_thread = threading.get_ident()
    # Endpoint is invoked on TestClient's ASGI thread, not this test thread.
    # Capture the thread running JSON validation and compare actual DB work.
    threads = {}
    original_validate, original_start = sessions.validate, sessions.start_session
    def validate(*args):
        threads['asgi'] = threading.get_ident()
        return original_validate(*args)
    def start(*args):
        threads['db'] = threading.get_ident()
        return original_start(*args)
    monkeypatch.setattr(sessions, 'validate', validate)
    monkeypatch.setattr(sessions, 'start_session', start)
    for device, identifier in [('SIM-001', 'CONTROL-A'), ('SIM-OTHER', 'CONTROL-B')]:
        assert client.post('/api/v1/sessions/start', headers=OP_HEADERS,
                           json={'device_id': device, 'session_id': identifier}).status_code == 202
    assert threads['asgi'] != threads['db'] and request_thread != threads['asgi']
    response = client.get('/api/v1/sessions?device_id=SIM-OTHER&limit=1', headers=OP_HEADERS)
    assert response.status_code == 200
    assert [row['session_id'] for row in response.json()] == ['CONTROL-B']
    assert len(client.get('/api/v1/sessions?limit=1&offset=1', headers=OP_HEADERS).json()) == 1
    assert client.get('/api/v1/sessions?limit=501', headers=OP_HEADERS).status_code == 422
    assert client.get('/api/v1/sessions?device_id=bad.id', headers=OP_HEADERS).status_code == 422


@pytest.mark.asyncio
async def test_alert_persistence_and_queue_overflow_do_not_block_live_loop(monkeypatch):
    from app.services.teacher_alert_service import TeacherAlertManager, TeacherAlertItem
    manager=TeacherAlertManager()
    manager._session_factory=object()
    entered,release=threading.Event(),threading.Event()
    def slow(records):
        entered.set()
        assert release.wait(2), 'Alert DB blocked the live event loop'
    monkeypatch.setattr(manager,'_commit_records',slow)
    item=TeacherAlertItem(alert_id='TEST-ONLY',device_id='A',session_id=None,source='TEST',
        triggered_at='2026-12-03T00:00:00Z',timestamp_ms=0,probability=.9,hold_seconds=10,
        hr_bpm=None,gsr_raw=None,movement_level=None)
    async def heartbeat():
        while not entered.is_set():await asyncio.sleep(.001)
        release.set()
    saved,_=await asyncio.gather(manager._persist_async(item),heartbeat())
    assert saved
    commit=Mock(side_effect=AssertionError('overflow performed foreground DB write'))
    monkeypatch.setattr(manager,'_commit_records',commit)
    manager._inbox=asyncio.Queue(maxsize=1)
    manager._tracker('A')
    manager._inbox.put_nowait((SimpleNamespace(device_id='A'),'BOOT'))
    manager.enqueue(SimpleNamespace(device_id='B'),'BOOT')
    assert manager.observation_drops==1 and ('alert_tracker','A') in manager._pending_records
    commit.assert_not_called()


@pytest.mark.asyncio
async def test_alert_storage_failure_retains_intent_and_prevents_sending(monkeypatch):
    from app.services.teacher_alert_service import TeacherAlertManager, TeacherAlertItem
    manager=TeacherAlertManager()
    manager._session_factory=object()
    monkeypatch.setattr(manager,'_commit_records',Mock(side_effect=OSError('unit disk full')))
    send=Mock(side_effect=AssertionError('must not send an unsaved intent'))
    monkeypatch.setattr(manager,'_send_telegram_if_configured',send)
    item=TeacherAlertItem(alert_id='TEST-ONLY',device_id='A',session_id=None,source='TEST',
        triggered_at='2026-12-03T00:00:00Z',timestamp_ms=0,probability=.9,hold_seconds=10,
        hr_bpm=None,gsr_raw=None,movement_level=None)
    await manager._deliver(item)
    assert item.delivery_status=='UNKNOWN'
    assert ('teacher_alert','TEST-ONLY') in manager._pending_records
    send.assert_not_called()


def test_capture_keeps_all_channels_without_hr_contact_and_requires_close(client):
    with SessionLocal() as db:
        from test_capture_calibration_gate import sample
        for at in range(60000,69000,1000):sample(db,at)
        # Missing HR alone keeps other channels; actual grace pauses capture.
        sample(db,69000,'GRACE');sample(db,72000,'GRACE')
        db.commit()
        run=db.query(CaptureRun).one()
        assert run.state=='OPEN' and run.sample_count==9
        capture_id=run.capture_id
    body={'subject_id':'NEW-PERSON','label':0,'context':'rest'}
    assert client.post(f'/api/v1/dataset/captures/{capture_id}/label',json=body,headers=OP_HEADERS).status_code==409


def test_annotations_are_append_only_scoped_and_no_window_crosses_a_label(client):
    with SessionLocal() as db:
        for i in range(130):store(db,i*1000)
        db.commit();capture_id=db.query(CaptureRun).one().capture_id
    url=f'/api/v1/dataset/captures/{capture_id}'
    client.post(url+'/close',headers=OP_HEADERS)
    assert client.post(url+'/label',headers=OP_HEADERS,json={'subject_id':'PERSON-A','label':0,'context':'rest'}).status_code==200
    body={'subject_id':'PERSON-A','expected_revision':1,'source':'self_report','reason':'Participant reported a change',
          'intervals':[{'start_ms':0,'end_ms':60000,'label':0,'context':'rest'},
                       {'start_ms':60000,'end_ms':129001,'label':1,'context':'stress_mild'}]}
    assert client.post(url+'/annotations',headers=OP_HEADERS,json=body).status_code==200
    assert client.post(url+'/annotations',headers=OP_HEADERS,json=body).status_code==409
    history=client.get(url+'/annotations',headers=OP_HEADERS).json()['revisions']
    assert [r['revision'] for r in history]==[1,2]
    windows=annotated_windows([{'timestamp_ms':i*1000} for i in range(130)],body['intervals'])
    assert windows and all(w['end_ms']<=60000 or w['start_ms']>=60000 for w in windows)
    assert client.post(url+'/annotations',json=body).status_code==401
    correction={**body,'subject_id':'PERSON-CORRECTED','expected_revision':2,'reason':'Correct participant identity'}
    assert client.post(url+'/annotations',headers=OP_HEADERS,json=correction).status_code==200
    summary=client.get('/api/v1/dataset/captures/summary',headers=OP_HEADERS).json()
    assert summary['last_subject_id']=='PERSON-CORRECTED'
    assert summary['known_subject_ids']==['PERSON-CORRECTED']
    assert summary['previous_batch']['label'] is None  # Mixed intervals are not one rest label.


def test_reset_only_applies_after_matching_ack_and_duplicate_is_idempotent(client,monkeypatch):
    runtime=app.state.mqtt
    monkeypatch.setattr(runtime,'connected',True)
    monkeypatch.setattr(runtime,'client',Mock(publish=Mock(return_value=SimpleNamespace(rc=0))))
    synchronize_device(runtime)
    url='/api/v1/devices/ESP-001/ai-reset'
    operation=client.post(url,headers=OP_HEADERS).json()
    assert operation['status']=='PENDING'
    assert client.post(url,headers=OP_HEADERS).json()['command_id']==operation['command_id']
    pending=runtime.ai_resets['ESP-001']
    ack=AiResetAck.model_validate({k:pending[k] for k in ('control_version','device_id','data_origin','boot_id','connection_id','request_id','command_id')}|
                                  {'message_type':'AI_RESET_ACK','result':'APPLIED'})
    identity=app.state.registry.identity('ESP-001','DEVICE')
    with pytest.raises(HTTPException):runtime.ai_reset_ack(identity,ack.model_copy(update={'boot_id':'OTHER-BOOT'}))
    runtime.ai_reset_ack(identity,ack);runtime.ai_reset_ack(identity,ack)
    assert client.get(url+'/'+operation['command_id'],headers=OP_HEADERS).json()['status']=='APPLIED'


@pytest.mark.asyncio
async def test_selected_device_is_not_starved_by_other_device_bursts():
    manager=WebSocketManager()
    class Socket:
        def __init__(self):self.sent=[]
        async def accept(self):pass
        async def send_json(self,value):self.sent.append(value)
    socket=Socket()
    await manager.connect(socket,'TARGET')
    await manager.broadcast({'device_id':'TARGET','timestamp_ms':123})
    for i in range(1000):await manager.broadcast({'device_id':'OTHER','timestamp_ms':i})
    await asyncio.sleep(.01)
    assert socket.sent==[{'device_id':'TARGET','timestamp_ms':123}]
    assert manager.coalesced==0
    await manager.shutdown()


@pytest.mark.asyncio
async def test_slow_persistence_leaves_asgi_event_loop_responsive(client,monkeypatch):
    runtime=app.state.mqtt;synchronize_device(runtime)
    identity=app.state.registry.identity('ESP-001','DEVICE')
    from app.services import telemetry_service as service
    actual=service._persist_incoming
    entered,release=threading.Event(),threading.Event()
    def slow(*args):
        entered.set()
        assert release.wait(5), 'ASGI heartbeat could not run while DB was blocked'
        return actual(*args)
    monkeypatch.setattr(service,'_persist_incoming',slow)
    ticks=0
    async def heartbeat():
        nonlocal ticks
        while not entered.is_set():await asyncio.sleep(.001)
        ticks+=1;release.set()
    with SessionLocal() as db:
        async def receive():
            await receive_telemetry(db,InboundTelemetry.model_validate(device_payload()),identity,runtime)
            assert ticks==1
        await asyncio.gather(receive(),heartbeat())
    assert ticks==1


@pytest.mark.asyncio
async def test_retired_topics_and_bad_packets_do_not_enter_active_pipeline(client):
    runtime=app.state.mqtt
    for topic,wire in [('asd/v1/devices/ESP-001/sensors/ppg','{}'),
                       ('asd-ease/v1/DEVICE/ESP-001/telemetry','{bad json')]:
        with pytest.raises((HTTPException,ValueError)):
            await runtime.process(topic,wire.encode(),False)


def test_report_index_reads_only_new_events_after_backfill(client):
    with SessionLocal() as db:
        for i in range(100):store(db,i*1000)
        db.commit()
    url='/api/v1/reports/ai?device_id=ESP-001'
    assert client.get(url,headers=OP_HEADERS).json()['items'][0]['record_count']==100
    statements=[]
    def capture(_conn,_cursor,sql,parameters,_context,_many):
        if 'FROM events' in sql:statements.append((sql,parameters))
    event.listen(engine,'before_cursor_execute',capture)
    try:assert client.get(url,headers=OP_HEADERS).json()['items'][0]['record_count']==100
    finally:event.remove(engine,'before_cursor_execute',capture)
    incremental = [(sql, parameters) for sql, parameters in statements if 'events.id >' in sql]
    assert incremental and all(100 in parameters for sql, parameters in incremental)
    # The explanation for this page is fetched by anchor ID, not by scanning
    # the event table again. Only the page's last/peak event is needed here.
    anchors = [(sql, parameters) for sql, parameters in statements if 'events.id IN' in sql]
    assert anchors and all(parameters == ('ESP-001', 100) for sql, parameters in anchors)
    assert len(incremental) + len(anchors) == len(statements)


def test_report_inference_counts_do_not_count_repeated_sequences(client):
    with SessionLocal() as db:
        for i,sequence in enumerate([1,2,1,2,3]):
            record=store(db,(i+1)*1000)
            snapshot=db.get(TelemetryHistory,record.snapshot_id)
            payload=json.loads(snapshot.payload_json)
            payload['inference']={'sequence':sequence}
            snapshot.payload_json=json.dumps(payload)
        db.commit()
    response=client.get('/api/v1/reports/ai?device_id=ESP-001',headers=OP_HEADERS).json()
    assert response['items'][0]['inference_count']==3
    assert response['items'][0]['record_count']==5


@pytest.mark.parametrize('lifecycle_version',[1,2])
def test_shared_report_history_matches_completed_model_window_not_latest_packet(client,lifecycle_version):
    from app.services.telemetry_service import persist_telemetry
    from test_telemetry import payload
    quality={'method':'engineering-v2','window_ms':8000,
             **{key:{'score':.8,'reason':'ok'} for key in ('hr','gsr','acceleration','rotation')}}
    with SessionLocal() as db:
        for second in range(73):
            frame=payload()|{'device_id':'ESP-001','session_id':'SESSION-A','schema_version':'1.3',
                'model_version':'shared_stress_all15_wesad_refit_v1','timestamp_ms':second*1000,
                'signal_quality':quality,'movement':{'score':None,'acceleration':{'x':0,'y':0,'z':9.8},'angular_velocity':None},
                'prediction':{'state':'ATTENTION','probability':.8},'inference':None}
            if second>=70:
                frame['inference']={'sequence':2,'evaluated_at_boot_ms':80000,'nominal_window_ms':60000,
                    'feature_version':'shared-stress-1hz-v1','policy_version':'shared-model-v1',
                    'raw_probability':.8,'calibrated_probability':None,'reason_code':'NONE',
                    'lifecycle':{'version':lifecycle_version,'window_seconds':60,'next_inference_ms':(80-second)*1000,
                        'observed_at_boot_ms':(second+10)*1000,'window_end_boot_ms':80000,'tier':'MODERATE'}}
                if lifecycle_version==2:frame['inference']['lifecycle']['grace_remaining_ms']=0
            persist_telemetry(db,InboundTelemetry.model_validate(frame).telemetry(),commit=False,
                              boot_id='BOOT-SHARED',connection_id='CONNECTION-A')
        db.commit()
        from app.db.models import Event
        event_id=db.query(Event).order_by(Event.id.desc()).first().id
    response=client.get(f'/api/v1/reports/ai/{event_id}/history?device_id=ESP-001',headers=OP_HEADERS)
    assert response.status_code==200
    data=response.json()
    assert data['model_window_known'] and data['window_kind']=='model_snapshot_1hz'
    assert (data['window_start_ms'],data['window_end_ms'])==(10000,70000)
    assert [row['telemetry']['timestamp_ms'] for row in data['items']]==list(range(10000,70000,1000))


def test_annotation_export_carries_revisions_and_retains_checksum(client):
    with SessionLocal() as db:
        for i in range(4):store(db,i*1000)
        db.commit();capture_id=db.query(CaptureRun).one().capture_id
    url=f'/api/v1/dataset/captures/{capture_id}'
    client.post(url+'/close',headers=OP_HEADERS)
    client.post(url+'/label',headers=OP_HEADERS,json={'subject_id':'PERSON-A','label':0,'context':'rest'})
    exported=client.get('/api/v1/dataset/captures/export?include_imports=false',headers=OP_HEADERS).json()['items'][0]
    assert exported['format']=='asd-labeled-snapshots-v2'
    assert exported['metadata']['annotation_revisions'][0]['source']=='operator_observation'
    assert client.post('/api/v1/dataset/captures/import',headers=OP_HEADERS,json=exported).json()['duplicate']
    exported['metadata']['annotation_revisions'][0]['intervals'][0]['label']=1
    assert client.post('/api/v1/dataset/captures/import',headers=OP_HEADERS,json=exported).status_code==422


@pytest.mark.parametrize('patch', [
    {'gsr_raw': 5000}, {'gsr_raw': 100.5}, {'hr_bpm': 2}, {'hr_bpm': True},
    {'signal_quality': {'ppg': 2, 'gsr': 1, 'imu': 1}},
])
def test_valid_checksum_does_not_make_invalid_sensor_values_valid(client, patch):
    from app.services.capture_bundle import checksum
    with SessionLocal() as db:
        store(db, 1000)
        db.commit()
        capture_id = db.query(CaptureRun).one().capture_id
    url = f'/api/v1/dataset/captures/{capture_id}'
    client.post(url+'/close', headers=OP_HEADERS)
    client.post(url+'/label', headers=OP_HEADERS,
                json={'subject_id': 'PERSON-A', 'label': 0, 'context': 'rest'})
    exported = client.get('/api/v1/dataset/captures/export?include_imports=false', headers=OP_HEADERS).json()['items'][0]
    exported['samples'][0].update(patch)
    exported['sha256'] = checksum(exported)
    assert client.post('/api/v1/dataset/captures/import', headers=OP_HEADERS, json=exported).status_code == 422
