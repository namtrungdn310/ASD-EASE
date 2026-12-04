import hashlib
import time

from fastapi.testclient import TestClient

from app.main import app
from app.db.database import SessionLocal
from app.services.operational_store import read_record, write_record
from app.services.teacher_sessions import client_label
from app.services.transactions import write_transaction
from tests.conftest import OP_HEADERS

ORIGIN = {'Origin': 'http://localhost:5173'}


def login(operator, phone):
    pair = operator.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS,
        json={'device_ids': ['ESP-001']}).json()
    response = phone.post('/api/v1/auth/teacher/login', headers=ORIGIN,
        json={'pair_id': pair['pair_id'], 'pin': pair['pin']})
    assert response.status_code == 200, response.text
    return hashlib.sha256(phone.cookies['asd_teacher'].encode()).hexdigest()


def test_multiple_named_phones_keep_independent_access_and_revoke_only_selected(client):
    with TestClient(app, headers={'User-Agent': 'Mozilla iPhone Safari/605'}) as first, TestClient(app,
        headers={'User-Agent': 'Mozilla Android Chrome/130'}) as second:
        a, b = login(client, first), login(client, second)
        phones = client.get('/api/v1/auth/teacher/sessions?device_id=ESP-001', headers=OP_HEADERS).json()
        assert {p['session_id'] for p in phones} == {a, b}
        assert {p['display_name'] for p in phones} == {'iPhone · Safari', 'Android · Chrome'}
        assert all(p['created_at'] and p['last_seen_at'] and p['status'] == 'active' for p in phones)
        assert client.get('/api/v1/auth/teacher/sessions?device_id=SIM-001', headers=OP_HEADERS).json() == []
        path = '/api/v1/auth/teacher/sessions/' + a
        assert client.patch(path, headers=OP_HEADERS, json={'display_name': '  iPhone của Trung  '}).json() == {'display_name': 'iPhone của Trung'}
        assert first.get('/api/v1/auth/teacher/sessions').status_code in (401, 403)
        assert first.patch(path, headers=ORIGIN, json={'display_name': 'no'}).status_code in (401, 403)
        assert first.delete(path, headers=ORIGIN).status_code in (401, 403)
        assert client.delete(path, headers=OP_HEADERS).status_code == 200
        assert first.post('/api/v1/auth/teacher/heartbeat', headers=ORIGIN).status_code == 401
        assert second.get('/api/v1/auth/teacher/me').status_code == 200
        records = client.get('/api/v1/auth/teacher/sessions', headers=OP_HEADERS).json()
        assert {p['session_id'] for p in records} == {b}
        # Revocation is retained internally so a removed phone cannot authenticate.
        with SessionLocal() as db:
            saved = read_record(db, 'teacher_session', a)
            assert saved['revoked'] and saved['display_name'] == 'iPhone của Trung'


def test_legacy_phone_gets_activity_without_inventing_creation_time_and_is_throttled(client):
    with TestClient(app, headers={'User-Agent': 'Mozilla iPhone Safari/605'}) as phone:
        key = login(client, phone)
        with SessionLocal() as db, write_transaction(db):
            old = read_record(db, 'teacher_session', key)
            old.pop('created_at'); old.pop('last_seen_at'); old.pop('client_label'); old.pop('display_name')
            write_record(db, 'teacher_session', key, old)
        before = client.get('/api/v1/auth/teacher/sessions', headers=OP_HEADERS).json()[0]
        assert before['created_at'] is None and before['last_seen_at'] is None
        assert phone.post('/api/v1/auth/teacher/heartbeat').status_code == 403
        assert phone.post('/api/v1/auth/teacher/heartbeat', headers=ORIGIN).status_code == 200
        with SessionLocal() as db:
            first = read_record(db, 'teacher_session', key)
        assert first['last_seen_at'] > 0 and first['client_label'] == 'iPhone · Safari'
        assert first['display_name'] == before['display_name']
        after = client.get('/api/v1/auth/teacher/sessions', headers=OP_HEADERS).json()[0]
        assert after['display_name'] == before['display_name']
        assert 'created_at' not in first
        assert phone.post('/api/v1/auth/teacher/heartbeat', headers=ORIGIN).status_code == 200
        with SessionLocal() as db:
            assert read_record(db, 'teacher_session', key)['last_seen_at'] == first['last_seen_at']
        assert client.patch('/api/v1/auth/teacher/sessions/' + key, headers=OP_HEADERS,
            json={'display_name': 'Máy của Tân'}).status_code == 200
        assert phone.post('/api/v1/auth/teacher/heartbeat', headers=ORIGIN).status_code == 200
        with SessionLocal() as db:
            assert read_record(db, 'teacher_session', key)['display_name'] == 'Máy của Tân'


def test_revoked_phone_can_pair_again_with_new_pin_without_restoring_old_session(client):
    with TestClient(app, headers={'User-Agent': 'Mozilla iPhone Safari/605'}) as phone:
        old_id = login(client, phone)
        old_token = phone.cookies['asd_teacher']
        assert client.delete('/api/v1/auth/teacher/sessions/' + old_id, headers=OP_HEADERS).status_code == 200
        assert phone.get('/api/v1/auth/teacher/me').status_code == 401
        new_id = login(client, phone)
        assert new_id != old_id
        assert phone.get('/api/v1/auth/teacher/me').status_code == 200
        assert phone.get('/api/v1/auth/teacher/me', headers={'Cookie': 'asd_teacher=' + old_token}).status_code == 401
        rows = client.get('/api/v1/auth/teacher/sessions', headers=OP_HEADERS).json()
        assert {row['session_id'] for row in rows} == {new_id}


def test_notification_status_is_scoped_and_does_not_expose_push_secrets(client, monkeypatch):
    with TestClient(app) as phone:
        monkeypatch.setattr(app.state.settings, 'web_push_enabled', True)
        key = login(client, phone)
        with SessionLocal() as db, write_transaction(db):
            write_record(db, 'push_subscription', 'TEST-ENDPOINT', {
                'owner': 'teacher:' + key, 'expires_at': time.time() + 1000, 'devices': ['ESP-001'],
                'endpoint': 'https://web.push.apple.com/SECRET', 'keys': {'auth': 'PRIVATE'}})
        response = client.get('/api/v1/auth/teacher/sessions?device_id=ESP-001', headers=OP_HEADERS)
        assert response.json()[0]['notification_status'] == 'registered'
        assert 'SECRET' not in response.text and 'PRIVATE' not in response.text
        client.delete('/api/v1/auth/teacher/sessions/' + key, headers=OP_HEADERS)
        assert client.get('/api/v1/auth/teacher/sessions?device_id=ESP-001', headers=OP_HEADERS).json() == []


def test_default_phone_name_is_frozen_across_presence_and_client_changes(client):
    with TestClient(app, headers={'User-Agent': 'Mozilla iPhone Safari/605'}) as phone:
        key = login(client, phone)
        with SessionLocal() as db, write_transaction(db):
            value = read_record(db, 'teacher_session', key)
            assert value['display_name'] == 'iPhone · Safari'
            value['last_seen_at'] = time.time() - 120
            write_record(db, 'teacher_session', key, value)
        before = client.get('/api/v1/auth/teacher/sessions', headers=OP_HEADERS).json()[0]
        assert phone.post('/api/v1/auth/teacher/heartbeat', headers={**ORIGIN, 'User-Agent': 'Mozilla Android Chrome'}).status_code == 200
        after = client.get('/api/v1/auth/teacher/sessions', headers=OP_HEADERS).json()[0]
        assert after['last_seen_at'] > before['last_seen_at']
        assert after['display_name'] == before['display_name'] == 'iPhone · Safari'


def test_phone_rename_validation_and_client_names(client):
    with TestClient(app) as phone:
        key = login(client, phone)
        path = '/api/v1/auth/teacher/sessions/' + key
        for name in (' ', 'a' * 49, 'bad\nname'):
            assert client.patch(path, headers=OP_HEADERS, json={'display_name': name}).status_code == 422
        assert client.patch(path, headers=OP_HEADERS, json={'display_name': 'ok', 'devices': ['OTHER']}).status_code == 422
    assert client_label('Mozilla iPad Safari') == 'iPad · Safari'
    assert client_label('Mozilla Android Firefox') == 'Android · Firefox'
    assert client_label('') == 'Trình duyệt'
