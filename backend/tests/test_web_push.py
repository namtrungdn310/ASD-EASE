import base64
import json
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.db.database import Base
from app.db.models import OperationalRecord
from app.services.operational_store import read_record, write_record
from app.services.teacher_alert_service import TeacherAlertManager
from app.services.transactions import write_transaction
from app.services.web_push import OUTBOX, SUBSCRIPTIONS, WebPushService, endpoint_id, validate_endpoint


@pytest.fixture
def push(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path/'push.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    private = ec.generate_private_key(ec.SECP256R1())
    path = tmp_path/'vapid.pem'
    path.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    settings = SimpleNamespace(web_push_enabled=True, web_push_private_key_file=path,
        web_push_subject='mailto:test@example.com', pwa_public_origin='https://192.168.137.1:8443',
        teacher_session_seconds=604800, operator_token=SecretStr('operator-test'), web_push_ttl_seconds=60)
    now = [1000.]
    sent = []
    service = WebPushService(settings, sessions, clock=lambda: now[0],
        sender=lambda subscription, payload, ttl: sent.append((subscription, payload, ttl)) or SimpleNamespace(status_code=201))
    point = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    keys = {'p256dh':base64.urlsafe_b64encode(point).rstrip(b'=').decode(), 'auth':base64.urlsafe_b64encode(b'a'*16).rstrip(b'=').decode()}
    owner = 'teacher:'+'a'*64
    with sessions() as db, write_transaction(db):
        write_record(db, 'teacher_session', 'a'*64, {'devices':['ESP-001'], 'expires_at':2000., 'revoked':False})
    value = SimpleNamespace(service=service, settings=settings, sessions=sessions, now=now, sent=sent,
        endpoint='https://web.push.apple.com/TEST', keys=keys, owner=owner)
    yield value
    engine.dispose()


def register(p):
    return p.service.register(p.owner, 2000, p.endpoint, p.keys, ['ESP-001'])


def commit_alert(p, **changes):
    alert = {'alert_id':'ALERT-1', 'device_id':'ESP-001', 'source':'LIVE_AI', 'acknowledged':False,
        'student_calmed':False, **changes}
    manager = TeacherAlertManager()
    manager._session_factory = p.sessions
    manager.bind_web_push(p.service)
    manager._commit_records({('teacher_alert',alert['alert_id']):alert})


def jobs(p):
    with p.sessions() as db:
        return [json.loads(r.payload_json) for r in db.scalars(select(OperationalRecord).where(OperationalRecord.namespace==OUTBOX))]


@pytest.mark.parametrize('endpoint', ['http://web.push.apple.com/a', 'https://127.0.0.1/x', 'https://192.168.1.1/x',
    'https://web.push.apple.com.evil.test/x', 'https://user@web.push.apple.com/x', 'https://web.push.apple.com:8000/x',
    'https://evil.test/fcm.googleapis.com', 'https://web.push.apple.com/x#fragment', 'https://[invalid', 'https://@web.push.apple.com/test'])
def test_push_blocks_arbitrary_outbound_endpoints(endpoint):
    with pytest.raises(HTTPException): validate_endpoint(endpoint)


def test_only_committed_live_alerts_queue_once_and_delivery_contains_no_health_values(push):
    p=push;register(p)
    commit_alert(p, source='TEST')
    assert jobs(p)==[]
    commit_alert(p, alert_id='LIVE-1')
    commit_alert(p, alert_id='LIVE-1')
    assert len(jobs(p))==1
    p.service.deliver_once()
    assert len(p.sent)==1 and jobs(p)[0]['state']=='SENT'
    assert set(p.sent[0][1])=={'version','alert_id','device_id','title','body','expires_at'}
    p.service.deliver_once()
    assert len(p.sent)==1


def test_alert_and_outbox_are_rolled_back_together(push):
    p=push;register(p)
    with pytest.raises(RuntimeError):
        with p.sessions() as db, write_transaction(db):
            alert={'alert_id':'ROLLBACK','device_id':'ESP-001','source':'LIVE_AI'}
            write_record(db,'teacher_alert','ROLLBACK',alert)
            p.service.queue_alert(db,alert)
            raise RuntimeError('rollback')
    assert jobs(p)==[]


def test_reduced_subscription_scope_cancels_already_queued_delivery(push):
    p=push;register(p);commit_alert(p)
    p.service.register(p.owner, 2000, p.endpoint, p.keys, [])
    p.service.deliver_once()
    assert p.sent==[] and jobs(p)[0]['state']=='CANCELLED'


@pytest.mark.parametrize('reason',['expired','revoked','acknowledged','calmed','unsubscribe'])
def test_obsolete_or_unauthorized_notifications_are_not_sent(push,reason):
    p=push;register(p);commit_alert(p)
    if reason=='expired':p.now[0]+=61
    elif reason=='unsubscribe':p.service.unsubscribe(p.owner,p.endpoint)
    else:
        with p.sessions() as db,write_transaction(db):
            if reason=='revoked':
                row=read_record(db,'teacher_session','a'*64);row['revoked']=True
                write_record(db,'teacher_session','a'*64,row)
            else:
                row=read_record(db,'teacher_alert','ALERT-1');row['acknowledged' if reason=='acknowledged' else 'student_calmed']=True
                write_record(db,'teacher_alert','ALERT-1',row)
    p.service.deliver_once()
    assert p.sent==[] and jobs(p)[0]['state'] in {'CANCELLED','EXPIRED'}


def test_provider_gone_removes_subscription(push):
    p=push;register(p);commit_alert(p)
    p.service.sender=lambda *args:SimpleNamespace(status_code=410)
    p.service.deliver_once()
    assert not p.service.status(p.owner,p.endpoint)['subscribed']
    assert jobs(p)[0]['state']=='CANCELLED'


def test_retry_is_bounded_and_timeout_is_not_blindly_retried(push):
    p=push;register(p);commit_alert(p)
    p.service.sender=lambda *args:SimpleNamespace(status_code=503)
    for _ in range(3):p.service.deliver_once();p.now[0]+=9
    assert jobs(p)[0]['state']=='FAILED' and jobs(p)[0]['attempts']==3
    commit_alert(p,alert_id='TIMEOUT')
    def timeout(*args):raise TimeoutError()
    p.service.sender=timeout;p.service.deliver_once();p.service.deliver_once()
    assert next(j for j in jobs(p) if j['alert_id']=='TIMEOUT')['state']=='UNKNOWN'


def test_registration_and_removal_cannot_take_over_another_active_session(push):
    p=push;register(p)
    with pytest.raises(HTTPException) as failure:
        p.service.register('teacher:'+'b'*64,2000,p.endpoint,p.keys,['OTHER'])
    assert failure.value.status_code==409
    p.service.unsubscribe('teacher:'+'b'*64,p.endpoint)
    assert p.service.status(p.owner,p.endpoint)['subscribed']
    assert not p.service.status('teacher:'+'b'*64,p.endpoint)['subscribed']


def test_invalid_crypto_keys_are_rejected(push):
    with pytest.raises(HTTPException):push.service.register(push.owner,2000,push.endpoint,{'auth':'abc','p256dh':'bad'},['ESP-001'])


def test_actual_pywebpush_encrypts_payload_and_signs_vapid_without_external_network(push,monkeypatch):
    import requests
    calls=[]
    class Session:
        max_redirects=None
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,endpoint,**kwargs):
            assert self.max_redirects==0
            calls.append((endpoint,kwargs))
            return SimpleNamespace(status_code=201,text='',headers={})
    monkeypatch.setattr(requests,'Session',Session)
    payload={'version':1,'alert_id':'ENCRYPTED-1','device_id':'ESP-001','expires_at':9999999999999}
    result=push.service._send({'endpoint':push.endpoint,'keys':push.keys},payload,60)
    assert result.status_code==201
    endpoint,request=calls[0]
    assert endpoint==push.endpoint and request['timeout']==5
    assert request['headers']['content-encoding']=='aes128gcm'
    assert request['headers']['TTL']=='60' and request['headers']['Urgency']=='high'
    assert request['headers']['Authorization'].startswith('vapid ')
    assert isinstance(request['data'],bytes) and b'ENCRYPTED-1' not in request['data']


def test_push_http_api_requires_teacher_scope_origin_and_valid_session(client,push):
    from app.db.database import SessionLocal
    from tests.conftest import OP_HEADERS
    settings=client.app.state.settings.model_copy(update={'web_push_enabled':True,
        'web_push_private_key_file':push.settings.web_push_private_key_file,'web_push_subject':'mailto:test@example.com'})
    service=WebPushService(settings,SessionLocal,sender=push.service.sender)
    client.app.state.web_push=service
    path='/api/v1/alerts/push/'
    assert client.get(path+'config').status_code==401
    pair=client.post('/api/v1/auth/teacher/pairing',headers=OP_HEADERS,json={'device_ids':['ESP-001']}).json()
    origin={'Origin':'http://localhost:5173'}
    login=client.post('/api/v1/auth/teacher/login',headers=origin,json={'pair_id':pair['pair_id'],'pin':pair['pin']})
    assert login.status_code==200 and login.json()['expires_in_seconds']==604800
    payload={'endpoint':push.endpoint,'keys':push.keys,'device_ids':['ESP-001']}
    assert client.post(path+'subscriptions',json=payload).status_code==403
    assert client.post(path+'subscriptions',headers=origin,json=payload|{'device_ids':['SIM-001']}).status_code==403
    assert client.post(path+'subscriptions',headers=origin,json=payload).status_code==200
    assert client.post(path+'subscriptions',headers=origin,json=payload|{'endpoint':'https://127.0.0.1/private'}).status_code==422
    result=client.post(path+'status',headers=origin,json={'endpoint':push.endpoint})
    assert result.json()=={'subscribed':True,'device_ids':['ESP-001']}
    assert result.headers['cache-control']=='no-store'
    assert client.post('/api/v1/auth/teacher/logout',headers=origin).status_code==200
    assert client.post(path+'status',headers=origin,json={'endpoint':push.endpoint}).status_code==401


def test_teacher_metrics_are_scoped_and_never_return_stale_history(client):
    from datetime import datetime,timedelta,timezone
    from app.db.database import SessionLocal
    from app.db.models import TelemetryHistory
    from tests.conftest import OP_HEADERS
    pair=client.post('/api/v1/auth/teacher/pairing',headers=OP_HEADERS,json={'device_ids':['ESP-001']}).json()
    assert client.post('/api/v1/auth/teacher/login',headers={'Origin':'http://localhost:5173'},
        json={'pair_id':pair['pair_id'],'pin':pair['pin']}).status_code==200
    assert client.get('/api/v1/teacher/telemetry?device_id=SIM-001').status_code==403
    assert client.get('/api/v1/teacher/telemetry?device_id=ESP-001').json()['telemetry'] is None
    with SessionLocal() as db:
        row=TelemetryHistory(device_id='ESP-001',session_id=None,stream_key='metrics-test',data_origin='DEVICE',timestamp_ms=1,
            firmware_version='test',model_version='none',schema_version='1.3',payload_json='{"device_id":"ESP-001","hr_bpm":72}',
            received_at=datetime.now(timezone.utc))
        db.add(row);db.commit()
    fresh=client.get('/api/v1/teacher/telemetry?device_id=ESP-001')
    assert fresh.json()['fresh'] and fresh.json()['telemetry']['hr_bpm']==72
    assert fresh.headers['cache-control']=='no-store'
    with SessionLocal() as db:
        row=db.scalar(select(TelemetryHistory).where(TelemetryHistory.stream_key=='metrics-test'))
        row.received_at=datetime.now(timezone.utc)-timedelta(seconds=6);db.commit()
    stale=client.get('/api/v1/teacher/telemetry?device_id=ESP-001').json()
    assert not stale['fresh'] and stale['telemetry'] is None
