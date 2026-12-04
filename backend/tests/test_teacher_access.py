import hashlib
from fastapi.testclient import TestClient
from app.main import app
from app.db.database import SessionLocal
from app.services.operational_store import read_record
from app.services.teacher_alert_service import TeacherAlertManager
from tests.conftest import OP_HEADERS
from tests.test_teacher_alerts import make_telemetry
import asyncio

ORIGIN = {"Origin": "http://localhost:5173"}

def pair(client):
    response = client.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS, json={'device_ids':['ESP-001']})
    assert response.status_code == 200, response.text
    return response.json()

def test_teacher_scope_one_use_pin_csrf_revocation_and_no_operator_privilege(client):
    info = pair(client)
    with TestClient(app) as phone:
        body = {'pair_id': info['pair_id'], 'pin': info['pin']}
        assert phone.post('/api/v1/auth/teacher/login', json=body).status_code == 403
        result = phone.post('/api/v1/auth/teacher/login', headers=ORIGIN, json=body)
        assert result.status_code == 200, result.text
        assert 'HttpOnly' in result.headers['set-cookie']
        assert 'asd_operator' not in result.headers['set-cookie']
        assert phone.post('/api/v1/auth/teacher/login', headers=ORIGIN, json=body).status_code == 401
        assert phone.get('/api/v1/auth/teacher/me').json()['device_ids'] == ['ESP-001']
        assert phone.get('/api/v1/alerts/status?device_id=ESP-001').status_code == 200
        assert phone.get('/api/v1/alerts/status?device_id=SIM-001').status_code == 403
        assert phone.get('/api/v1/devices').status_code in (401,403)
        assert phone.post('/api/v1/alerts/telegram', headers=ORIGIN, json={'enabled':False}).status_code in (401,403)
        assert phone.post('/api/v1/alerts/snooze', json={'device_id':'ESP-001'}).status_code == 403
        assert phone.post('/api/v1/alerts/snooze', headers=ORIGIN, json={'device_id':'SIM-001'}).status_code == 403
        assert phone.post('/api/v1/alerts/snooze', headers=ORIGIN, json={'device_id':'ESP-001'}).status_code == 200
        token = phone.cookies.get('asd_teacher')
        key = hashlib.sha256(token.encode()).hexdigest()
        assert client.delete('/api/v1/auth/teacher/sessions/'+key,headers=OP_HEADERS).status_code == 200
        assert phone.get('/api/v1/auth/teacher/me').status_code == 401

def test_pin_attempts_persist_and_lock(client):
    info=pair(client)
    wrong='000000' if info['pin']!='000000' else '111111'
    for _ in range(5):
        assert client.post('/api/v1/auth/teacher/login',headers=ORIGIN,json={'pair_id':info['pair_id'],'pin':wrong}).status_code==401
    assert client.post('/api/v1/auth/teacher/login',headers=ORIGIN,json={'pair_id':info['pair_id'],'pin':info['pin']}).status_code==401
    with SessionLocal() as db:
        stored=read_record(db,'teacher_pair',info['pair_id'])
        assert stored['attempts']==5 and info['pin'] not in str(stored)

def test_alert_gap_boot_source_restart_ack_and_snooze_are_durable(client,tmp_path):
    clock=[1000.0]
    manager=TeacherAlertManager(config_path=tmp_path/'none',clock=lambda:clock[0])
    manager.bind_storage(SessionLocal)
    async def run():
        for second in range(11):
            clock[0]=1000+second
            result=await manager.observe_telemetry(make_telemetry(second*1000,.95),boot_id='B1')
        assert result is not None
        alert_id=result.alert_id
        manager.acknowledge_alert(alert_id,acknowledged_by='Teacher')
        manager.snooze_device('ESP32-001',minutes=3)
        await manager.shutdown()
        other=TeacherAlertManager(config_path=tmp_path/'none',clock=lambda:clock[0])
        other.bind_storage(SessionLocal)
        assert other.find_alert(alert_id).acknowledged
        assert other._trackers['ESP32-001'].snoozed_until_epoch>clock[0]
        assert other._trackers['ESP32-001'].high_hold_ms==0
        clock[0]+=20
        assert await other.observe_telemetry(make_telemetry(30000,.95),boot_id='B1') is None
        assert other._trackers['ESP32-001'].high_hold_ms==0
        await other.observe_telemetry(make_telemetry(1000,.95),boot_id='B2')
        assert other._trackers['ESP32-001'].high_hold_ms==0
        synthetic=make_telemetry(99999,.95).model_copy(update={'data_origin':__import__('app.core.enums',fromlist=['DataOrigin']).DataOrigin.SYNTHETIC})
        await other.observe_telemetry(synthetic,boot_id='B2')
        assert other._trackers['ESP32-001'].last_timestamp_ms==1000
        await other.shutdown()
    asyncio.run(run())
