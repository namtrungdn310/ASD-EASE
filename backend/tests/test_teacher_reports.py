"""Phone report reads and deletions are limited to paired devices."""
import pytest
from conftest import OP_HEADERS


@pytest.mark.parametrize('kind,period,remaining', [('day', '2026-12-03', 2), ('month', '2026-12', 1)])
def test_phone_deletes_only_confirmed_day_or_month_and_requires_valid_session(client, kind, period, remaining):
    from app.db.database import SessionLocal
    from app.db.models import Event, TelemetryHistory
    from test_report_period import at

    with SessionLocal() as db:
        at(db, 1000, '2026-11-30T03:00:00')
        at(db, 10000, '2026-12-03T03:00:00')
        at(db, 20000, '2026-12-04T03:00:00')
        at(db, 10000, '2026-12-03T03:00:00', device='ESP-OTHER')
        db.commit()
        snapshots = db.query(TelemetryHistory).count()
    pairing = client.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS,
                          json={'device_ids': ['ESP-001']}).json()
    origin = {'Origin': 'http://localhost:5173'}
    assert client.post('/api/v1/auth/teacher/login', headers=origin,
                       json={'pair_id': pairing['pair_id'], 'pin': pairing['pin']}).status_code == 200
    scope_query = dict(device_id='ESP-001', period_kind=kind, period=period)
    scope = client.get('/api/v1/reports/ai', params=scope_query).json()
    params = scope_query | dict(through_event_id=scope['through_event_id'],
                               expected_count=scope['total'], scope_revision=scope['scope_revision'])
    assert client.delete('/api/v1/reports/ai', params=params).status_code == 403
    assert client.delete('/api/v1/reports/ai', params=params, headers={'Origin': 'https://untrusted.example'}).status_code == 403
    assert client.delete('/api/v1/reports/ai', params=params | {'device_id': 'ESP-OTHER'}, headers=origin).status_code == 403
    result = client.delete('/api/v1/reports/ai', params=params, headers=origin)
    assert result.status_code == 200, result.text
    assert result.json()['deleted_reports'] == 3 - remaining
    with SessionLocal() as db:
        assert db.query(Event).filter(Event.device_id == 'ESP-001').count() == remaining
        assert db.query(Event).filter(Event.device_id == 'ESP-OTHER').count() == 1
        assert db.query(TelemetryHistory).count() == snapshots
    assert client.delete('/api/v1/reports/ai', params=params, headers=origin).status_code == 409
    assert client.post('/api/v1/auth/teacher/logout', headers=origin).status_code == 200
    assert client.delete('/api/v1/reports/ai', params=params, headers=origin).status_code == 401


def test_phone_reports_require_pairing_and_limit_every_read_to_device(client):
    assert client.get('/api/v1/reports/ai?device_id=ESP-001').status_code == 401
    pair = client.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS,
                       json={'device_ids': ['ESP-001']}).json()
    origin = {'Origin': 'http://localhost:5173'}
    assert client.post('/api/v1/auth/teacher/login', headers=origin,
                       json={'pair_id': pair['pair_id'], 'pin': pair['pin']}).status_code == 200
    response = client.get('/api/v1/reports/ai?device_id=ESP-001')
    assert response.status_code == 200 and response.json()['total'] == 0
    assert client.get('/api/v1/reports/ai?device_id=SIM-001').status_code == 403
    assert client.get('/api/v1/reports/ai/1/history?device_id=SIM-001').status_code == 403
    # Scope is checked before lookup; missing own events may return 404.
    assert client.get('/api/v1/reports/ai/1/history?device_id=ESP-001').status_code == 404
    assert client.get('/api/v1/events?device_id=ESP-001').status_code == 401
    assert client.delete('/api/v1/reports/ai?device_id=ESP-001&period_kind=day&period=2026-12-04'
                         '&through_event_id=1&expected_count=1&scope_revision=' + 'a'*32,
                         headers=origin).status_code == 409
    assert client.post('/api/v1/auth/teacher/logout', headers=origin).status_code == 200
    assert client.get('/api/v1/reports/ai?device_id=ESP-001').status_code == 401



def test_phone_clear_all_is_scoped_and_preserves_snapshots_and_packets_after_confirmation(client):
    from app.db.database import SessionLocal
    from app.db.models import Event, TelemetryHistory
    from test_ai_reports import store

    with SessionLocal() as db:
        store(db, 1000)
        store(db, 1000, device='ESP-OTHER')
        db.commit()
    pair = client.post('/api/v1/auth/teacher/pairing', headers=OP_HEADERS,
                       json={'device_ids': ['ESP-001']}).json()
    origin = {'Origin': 'http://localhost:5173'}
    assert client.post('/api/v1/auth/teacher/login', headers=origin,
                       json={'pair_id': pair['pair_id'], 'pin': pair['pin']}).status_code == 200
    scope = client.get('/api/v1/reports/ai?device_id=ESP-001').json()
    params = dict(device_id='ESP-001', through_event_id=scope['through_event_id'],
                  expected_count=scope['total'], scope_revision=scope['scope_revision'])
    assert client.delete('/api/v1/reports/ai/all', params=params).status_code == 403
    assert client.delete('/api/v1/reports/ai/all', params=params | {'device_id': 'ESP-OTHER'}, headers=origin).status_code == 403
    with SessionLocal() as db:
        store(db, 2000)
        db.commit()
        snapshots = db.query(TelemetryHistory).count()
    removed = client.delete('/api/v1/reports/ai/all', params=params, headers=origin)
    assert removed.status_code == 200, removed.text
    assert removed.json()['deleted_reports'] == 1
    assert removed.json()['deleted_packets'] == 1
    with SessionLocal() as db:
        assert db.query(TelemetryHistory).count() == snapshots
        assert db.query(Event).filter(Event.device_id == 'ESP-OTHER').count() == 1
        assert db.query(Event).filter(Event.device_id == 'ESP-001').one().timestamp_ms == 2000
    assert client.delete('/api/v1/reports/ai/all', params=params, headers=origin).status_code == 409
    assert client.get('/api/v1/reports/ai?device_id=ESP-001').json()['total'] == 1
    assert client.post('/api/v1/auth/teacher/logout', headers=origin).status_code == 200
    assert client.delete('/api/v1/reports/ai/all', params=params, headers=origin).status_code == 401


def test_operator_clear_all_requires_a_current_snapshot_and_clears_all_dates_for_only_one_device(client):
    from app.db.database import SessionLocal
    from test_report_period import at

    with SessionLocal() as db:
        at(db, 1000, '2026-11-01T03:00:00')
        at(db, 10000, '2026-12-01T03:00:00')
        db.commit()
    scope = client.get('/api/v1/reports/ai?device_id=ESP-001', headers=OP_HEADERS).json()
    params = dict(device_id='ESP-001', through_event_id=scope['through_event_id'],
                  expected_count=scope['total'], scope_revision=scope['scope_revision'])
    assert client.delete('/api/v1/reports/ai/all', params={'device_id': 'ESP-001'}, headers=OP_HEADERS).status_code == 422
    assert client.delete('/api/v1/reports/ai/all', params=params | {'expected_count': 99}, headers=OP_HEADERS).status_code == 409
    deleted = client.delete('/api/v1/reports/ai/all', params=params, headers=OP_HEADERS)
    assert deleted.status_code == 200 and deleted.json()['deleted_reports'] == 2
    assert client.get('/api/v1/reports/ai?device_id=ESP-001', headers=OP_HEADERS).json()['total'] == 0
