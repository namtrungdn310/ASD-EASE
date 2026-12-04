import json
from datetime import datetime, timedelta, timezone

import pytest

from app.db.database import SessionLocal
from app.db.models import Event, TelemetryHistory, OperationalRecord
from conftest import OP_HEADERS
from test_ai_reports import store, clear_period


def at(db, millis, received, **kwargs):
    event = store(db, millis, **kwargs)
    event.created_at = datetime.fromisoformat(received).replace(tzinfo=timezone.utc)
    db.flush()
    return event


def page(client, kind=None, value=None, page=1):
    params = {'device_id': 'ESP-001', 'page': page}
    if kind is not None:
        params.update(period_kind=kind, period=value)
    response = client.get('/api/v1/reports/ai', params=params, headers=OP_HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def test_vietnam_midnight_splits_existing_and_new_episodes_without_modifying_observations(client):
    with SessionLocal() as db:
        for ms, received in [(1000, '2026-11-30T16:59:58'), (2000, '2026-11-30T16:59:59'),
                             (3000, '2026-11-30T17:00:00'), (4000, '2026-11-30T17:00:01')]:
            at(db, ms, received)
        # A pre-upgrade cursor must be rebuilt, not silently leave cross-day groups.
        db.add(OperationalRecord(namespace='report_cursor', key='ESP-001',
            payload_json=json.dumps({'cursor': 4, 'active': None})))
        db.commit()
    all_rows = page(client)
    assert all_rows['total'] == 2
    assert [row['record_count'] for row in all_rows['items']] == [2, 2]
    nov = page(client, 'day', '2026-11-30')
    dec = page(client, 'day', '2026-12-01')
    assert nov['total'] == dec['total'] == 1
    assert nov['items'][0]['timestamp_ms'] == 1000
    assert dec['items'][0]['timestamp_ms'] == 3000
    assert page(client, 'month', '2026-11')['total'] == 1
    assert page(client, 'month', '2026-12')['total'] == 1
    assert dec['timezone'] == 'Asia/Ho_Chi_Minh'
    with SessionLocal() as db:
        assert db.query(Event).count() == db.query(TelemetryHistory).count() == 4


def test_filter_is_applied_before_count_and_pagination(client):
    with SessionLocal() as db:
        for i in range(13):
            received = datetime(2026, 12, 3, 3, tzinfo=timezone.utc) + timedelta(seconds=i * 10)
            at(db, (i + 1) * 10000, received.isoformat())
        at(db, 150000, '2026-12-04T03:00:00')
        db.commit()
    assert page(client)['total'] == 14
    result = page(client, 'day', '2026-12-03', 2)
    assert result['total'] == 13 and len(result['items']) == 3
    assert result['page'] == 2 and result['through_event_id'] > 0
    assert page(client, 'day', '2026-12-05')['total'] == 0


def test_scoped_delete_keeps_next_day_other_device_labels_source_and_new_packets(client):
    with SessionLocal() as db:
        at(db, 1000, '2026-11-30T16:59:59')
        at(db, 2000, '2026-11-30T17:00:00')
        at(db, 3000, '2026-11-30T17:00:01')
        at(db, 1000, '2026-11-30T17:00:00', device='ESP-OTHER')
        db.commit()
    selected = page(client, 'day', '2026-12-01')
    assert selected['total'] == 1 and selected['items'][0]['record_count'] == 2
    with SessionLocal() as db:
        # A packet arriving during confirmation extends the same alert episode.
        at(db, 4000, '2026-11-30T17:00:02')
        db.commit()
        snapshots = db.query(TelemetryHistory).count()
    deleted = clear_period(client, 'ESP-001', 'day', '2026-12-01', selected)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()['deleted_reports'] == 1 and deleted.json()['deleted_packets'] == 2
    remaining = page(client, 'day', '2026-12-01')
    assert remaining['total'] == 1 and remaining['items'][0]['timestamp_ms'] == 4000
    assert page(client, 'day', '2026-11-30')['total'] == 1
    with SessionLocal() as db:
        assert db.query(TelemetryHistory).count() == snapshots
        assert db.query(Event).filter(Event.device_id == 'ESP-OTHER').count() == 1
    assert page(client, 'day', '2026-12-01')['items'] == remaining['items']


def test_month_delete_includes_whole_month_and_rejects_stale_confirmation(client):
    with SessionLocal() as db:
        at(db, 1000, '2026-11-30T16:59:59')
        at(db, 2000, '2026-11-30T17:00:00')
        at(db, 10000, '2026-12-31T16:59:59')
        at(db, 11000, '2026-12-31T17:00:00')
        db.commit()
    selected = page(client, 'month', '2026-12')
    assert selected['total'] == 2
    assert clear_period(client, 'ESP-001', 'month', '2026-12', selected).status_code == 200
    assert clear_period(client, 'ESP-001', 'month', '2026-12', selected).status_code == 409
    assert page(client, 'month', '2026-12')['total'] == 0
    assert page(client)['total'] == 2
    with SessionLocal() as db:
        at(db, 12000, '2026-12-03T03:00:00')
        db.commit()
    assert page(client, 'month', '2026-12')['total'] == 1  # No stale cursor hides a reused SQLite ID.


@pytest.mark.parametrize('kind,value', [('day', '2026-02-29'), ('day', '2026-12-3'),
    ('month', '2026-13'), ('month', '2026-12-03'), ('all', '2026-12'), ('day', ''), ('month', '9999-12')])
def test_invalid_period_never_falls_back_to_unfiltered_operation(client, kind, value):
    params = dict(device_id='ESP-001', period_kind=kind, period=value)
    assert client.get('/api/v1/reports/ai', params=params, headers=OP_HEADERS).status_code == 422
    assert client.delete('/api/v1/reports/ai', params=params | {'through_event_id': 10, 'expected_count': 1}, headers=OP_HEADERS).status_code == 422


def test_delete_without_period_is_forbidden_and_requires_operator(client):
    with SessionLocal() as db:
        at(db, 1000, '2026-12-03T03:00:00')
        db.commit()
    assert client.delete('/api/v1/reports/ai?device_id=ESP-001', headers=OP_HEADERS).status_code == 422
    assert client.get('/api/v1/reports/ai?device_id=ESP-001&period=2026-12-03', headers=OP_HEADERS).status_code == 422
    assert client.delete('/api/v1/reports/ai?device_id=ESP-001&period_kind=day&period=2026-12-03&through_event_id=1&expected_count=1').status_code == 401
    assert page(client)['total'] == 1


def test_old_confirmation_cannot_delete_new_reports_even_if_sqlite_reuses_ids(client):
    with SessionLocal() as db:
        at(db, 1000, '2026-12-03T03:00:00')
        db.commit()
    old = page(client, 'day', '2026-12-03')
    assert clear_period(client, 'ESP-001', 'day', '2026-12-03', old).status_code == 200
    with SessionLocal() as db:
        at(db, 2000, '2026-12-03T03:00:01')
        db.commit()
    assert clear_period(client, 'ESP-001', 'day', '2026-12-03', old).status_code == 409
    assert page(client, 'day', '2026-12-03')['total'] == 1
