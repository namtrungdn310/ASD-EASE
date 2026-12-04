import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.v1 import teacher_auth
from app.db.database import SessionLocal
from app.main import app
from app.services.operational_store import read_record, write_record
from app.services.transactions import write_transaction
from tests.conftest import OP_HEADERS


ORIGIN = {'Origin': 'http://localhost:5173'}


def create(client, previous=None):
    body = {'device_ids': ['ESP-001']}
    if previous:
        body['previous_pair_id'] = previous
    result = client.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS, json=body)
    assert result.status_code == 200, result.text
    assert result.headers['cache-control'] == 'no-store'
    return result.json()


def status(client, pair):
    return client.get('/api/v1/auth/teacher/pairing/' + pair['pair_id'], headers=OP_HEADERS)


def login(phone, pair):
    return phone.post('/api/v1/auth/teacher/login', headers=ORIGIN,
                      json={'pair_id': pair['pair_id'], 'pin': pair['pin']})


def test_status_is_operator_only_read_only_and_contains_no_pin_or_credentials(client, monkeypatch):
    clock = [time.time()]
    monkeypatch.setattr(teacher_auth, 'time', SimpleNamespace(time=lambda: clock[0]))
    pair = create(client)
    path = '/api/v1/auth/teacher/pairing/' + pair['pair_id']
    assert client.get(path).status_code in (401, 403)
    with SessionLocal() as db:
        original = read_record(db, 'teacher_pair', pair['pair_id'])
    response = status(client, pair)
    assert response.headers['cache-control'] == 'no-store'
    assert response.json() == {'state': 'available', 'expires_in_seconds': 300}
    clock[0] += 1
    assert status(client, pair).json()['expires_in_seconds'] == 299
    with SessionLocal() as db:
        assert read_record(db, 'teacher_pair', pair['pair_id']) == original
    with TestClient(app) as phone:
        assert login(phone, pair).status_code == 200
        assert phone.get(path).status_code in (401, 403)
    assert status(client, pair).json()['state'] == 'used'


def test_replacement_invalidates_old_pin_but_keeps_already_paired_phone(client):
    first = create(client)
    second = create(client, first['pair_id'])
    assert status(client, first).json()['state'] == 'replaced'
    with TestClient(app) as phone:
        assert login(phone, first).status_code == 401
        assert login(phone, second).status_code == 200
        third = create(client, second['pair_id'])
        assert phone.get('/api/v1/auth/teacher/me').status_code == 200
        with TestClient(app) as other:
            assert login(other, third).status_code == 200
        assert phone.get('/api/v1/auth/teacher/me').status_code == 200


def test_expired_and_locked_states_allow_fresh_pairing(client, monkeypatch):
    clock = [time.time()]
    monkeypatch.setattr(teacher_auth, 'time', SimpleNamespace(time=lambda: clock[0]))
    expired = create(client)
    clock[0] += 300
    assert status(client, expired).json() == {'state': 'expired', 'expires_in_seconds': 0}
    with TestClient(app) as phone:
        assert login(phone, expired).status_code == 401
        fresh = create(client, expired['pair_id'])
        wrong = '000000' if fresh['pin'] != '000000' else '111111'
        for _ in range(5):
            assert phone.post('/api/v1/auth/teacher/login', headers=ORIGIN,
                              json={'pair_id': fresh['pair_id'], 'pin': wrong}).status_code == 401
        assert status(client, fresh).json()['state'] == 'locked'
        assert login(phone, create(client, fresh['pair_id'])).status_code == 200


def test_replacement_cannot_revoke_another_device_and_missing_pair_can_recover(client):
    pair = create(client)
    with SessionLocal() as db, write_transaction(db):
        old = read_record(db, 'teacher_pair', pair['pair_id'])
        old['devices'] = ['OTHER-DEVICE']
        write_record(db, 'teacher_pair', pair['pair_id'], old)
    result = client.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS,
                         json={'device_ids': ['ESP-001'], 'previous_pair_id': pair['pair_id']})
    assert result.status_code == 409
    with SessionLocal() as db:
        assert not read_record(db, 'teacher_pair', pair['pair_id']).get('revoked')
    assert client.get('/api/v1/auth/teacher/pairing/MISSING-PAIR', headers=OP_HEADERS).status_code == 404
    assert status(client, create(client, 'MISSING-PAIR')).json()['state'] == 'available'
