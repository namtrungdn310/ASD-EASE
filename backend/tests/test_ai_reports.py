from datetime import datetime, timedelta, timezone
import pytest

from app.db.database import SessionLocal
from app.db.models import Event, TelemetryHistory
from app.schemas.ingestion import InboundTelemetry
from app.services.telemetry_service import persist_telemetry
from conftest import OP_HEADERS
from test_telemetry import payload


def store(db, timestamp_ms, *, device="ESP-001", boot="BOOT-A", session="S-A", origin="DEVICE",
          state="ATTENTION", probability=.8, model="test-model", hr=80):
    frame = payload() | {"device_id": device, "data_origin": origin, "session_id": session,
                         "timestamp_ms": timestamp_ms, "hr_bpm": hr, "model_version": model,
                         "prediction": {"state": state, "probability": probability}}
    persist_telemetry(db, InboundTelemetry.model_validate(frame).telemetry(), commit=False,
                      boot_id=boot, connection_id="CONN-A")
    db.flush()
    return db.query(Event).order_by(Event.id.desc()).first()


def test_ai_reports_filter_before_limit_and_return_probability(client):
    base = datetime(2026, 11, 15, tzinfo=timezone.utc)
    with SessionLocal() as db:
        db.add(Event(device_id="ESP-001", session_id=None, state="ATTENTION", probability=.73,
                     timestamp_ms=1000, created_at=base))
        # Unavailable predictions must not consume the report's 100-row limit.
        db.add_all(Event(device_id="ESP-001", session_id=None, state="UNCERTAIN", probability=None,
                         timestamp_ms=2000 + i, created_at=base + timedelta(seconds=i + 1)) for i in range(105))
        db.add(Event(device_id="ESP-001", session_id=None, state="ATTENTION", probability=None,
                     timestamp_ms=3000, created_at=base + timedelta(seconds=120)))
        db.add(Event(device_id="SIM-OTHER", session_id=None, state="ATTENTION", probability=.9,
                     timestamp_ms=4000, created_at=base + timedelta(seconds=121)))
        db.add(Event(device_id="ESP-001", session_id=None, state="NORMAL", probability=.1,
                     timestamp_ms=5000, created_at=base + timedelta(seconds=122)))
        db.commit()
    response = client.get("/api/v1/events?device_id=ESP-001&attention_only=true", headers=OP_HEADERS)
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["state"] == "ATTENTION" and rows[0]["probability"] == .73
    assert rows[0]["timestamp_ms"] == 1000


def test_event_endpoint_keeps_existing_default_and_auth(client):
    with SessionLocal() as db:
        db.add(Event(device_id="ESP-001", session_id=None, state="UNCERTAIN", probability=None, timestamp_ms=1000))
        db.commit()
    assert client.get("/api/v1/events").status_code == 401
    rows = client.get("/api/v1/events", headers=OP_HEADERS).json()
    assert len(rows) == 1 and rows[0]["state"] == "UNCERTAIN"
    assert rows[0]["probability"] is None


def test_ai_report_paginates_groups_beyond_100_raw_records(client):
    base = datetime(2026, 11, 15, tzinfo=timezone.utc)
    with SessionLocal() as db:
        for group in range(25):
            for sample in range(5):
                second = group * 10 + sample
                store(db, second * 1000, probability=.5 + sample * .1)
        db.commit()
    all_ids = []
    for page, expected in [(1, 10), (2, 10), (3, 5)]:
        response = client.get(f"/api/v1/reports/ai?device_id=ESP-001&page={page}", headers=OP_HEADERS)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 25 and data["page"] == page and len(data["items"]) == expected
        assert all(row["record_count"] == 5 and row["reason"] is None and row["probability"] == .9 for row in data["items"])
        all_ids.extend(row["id"] for row in data["items"])
    assert len(set(all_ids)) == 25
    assert client.get("/api/v1/reports/ai?device_id=ESP-001&page=0", headers=OP_HEADERS).status_code == 422
    assert client.get("/api/v1/reports/ai?device_id=ESP-001").status_code == 401


def test_clear_ai_reports_removes_events_for_device(client):
    with SessionLocal() as db:
        db.add(Event(device_id="ESP-001", state="ATTENTION", probability=.8, timestamp_ms=1000))
        db.add(Event(device_id="ESP-002", state="ATTENTION", probability=.8, timestamp_ms=1000))
        db.commit()
    res = client.delete("/api/v1/reports/ai?device_id=ESP-001", headers=OP_HEADERS)
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    res1 = client.get("/api/v1/reports/ai?device_id=ESP-001", headers=OP_HEADERS)
    assert res1.json()["total"] == 0
    res2 = client.get("/api/v1/reports/ai?device_id=ESP-002", headers=OP_HEADERS)
    assert res2.json()["total"] == 1


def test_history_returns_saved_values_and_nulls_after_new_connection(client):
    with SessionLocal() as db:
        store(db, 1000, hr=81)
        store(db, 2000, hr=None)
        row = store(db, 6000, hr=83)
        event_id = row.id
        db.commit()
    # Không dùng live buffer; DB session mới đọc lại dữ liệu bền vững.
    url = f"/api/v1/reports/ai/{event_id}/history?device_id=ESP-001"
    assert client.get(url).status_code == 401
    data = client.get(url, headers=OP_HEADERS).json()
    assert data["status"] == "available" and data["window_kind"] == "observation_context"
    assert data["model_window_known"] is False and data["inference_id"] is None and data["reason"] is None
    assert [i["telemetry"]["hr_bpm"] for i in data["items"]] == [81, None, 83]
    assert [i["telemetry"]["timestamp_ms"] for i in data["items"]] == [1000, 2000, 6000]
    assert all(i["received_at"] for i in data["items"])
    assert client.get(url.replace("ESP-001", "ESP-OTHER"), headers=OP_HEADERS).status_code == 404


def test_history_scope_and_context_never_mix_boot_session_origin_model_or_future(client):
    with SessionLocal() as db:
        store(db, 1000, hr=81)
        store(db, 3000, boot="BOOT-B", hr=91)
        store(db, 4000, session="S-OTHER", hr=92)
        store(db, 5000, origin="SYNTHETIC", hr=93)
        store(db, 6000, model="other-model", hr=94)
        store(db, 7000, device="ESP-OTHER", hr=95)
        anchor = store(db, 8000, hr=82).id
        store(db, 9000, hr=99)
        db.commit()
    data = client.get(f"/api/v1/reports/ai/{anchor}/history?device_id=ESP-001", headers=OP_HEADERS).json()
    assert [r["telemetry"]["hr_bpm"] for r in data["items"]] == [81, 82]
    assert data["boot_id"] == "BOOT-A" and data["window_end_ms"] == 8000


def test_normal_unknown_and_missing_packets_break_groups_and_counts_are_not_inferences(client):
    with SessionLocal() as db:
        store(db, 1000)
        store(db, 2000)
        store(db, 3000, state="NORMAL", probability=.1)
        store(db, 4000)
        store(db, 5000, state="UNCERTAIN", probability=None)
        store(db, 6000)
        store(db, 12000)
        store(db, 13000, boot="BOOT-B")
        store(db, 14000, boot="BOOT-B", model="model-B")
        db.commit()
    rows = client.get("/api/v1/reports/ai?device_id=ESP-001", headers=OP_HEADERS).json()
    assert rows["total"] == 6
    assert sorted(r["record_count"] for r in rows["items"]) == [1, 1, 1, 1, 1, 2]
    assert all(r["inference_count"] is None and r["reason"] is None for r in rows["items"])
    assert all(r["time_basis"] == "backend_received_at" for r in rows["items"])
    assert next(r for r in rows["items"] if r["record_count"] == 2)["duration_ms"] == 1000


def test_legacy_event_has_no_fabricated_history_duration_or_boot(client):
    with SessionLocal() as db:
        old = Event(device_id="ESP-001", session_id=None, state="ATTENTION", probability=.9, timestamp_ms=15000)
        db.add(old)
        db.commit()
        event_id = old.id
    event = client.get("/api/v1/reports/ai?device_id=ESP-001", headers=OP_HEADERS).json()["items"][0]
    assert event["duration_ms"] == 0 and not event["history_available"]
    assert event["data_origin"] == "UNKNOWN" and event["boot_id"] is None and event["model_version"] is None
    data = client.get(f"/api/v1/reports/ai/{event_id}/history?device_id=ESP-001", headers=OP_HEADERS).json()
    assert data["status"] == "unavailable" and data["items"] == []


def test_ingestion_duplicate_is_one_snapshot_and_report_clear_does_not_touch_other_device(client):
    frame = payload() | {"prediction": {"state": "ATTENTION", "probability": .7}}
    assert client.post("/api/v1/telemetry", json=frame).status_code == 202
    assert client.post("/api/v1/telemetry", json=frame).json()["duplicate"]
    with SessionLocal() as db:
        assert db.query(TelemetryHistory).count() == 1
        store(db, 5000, device="ESP-OTHER")
        db.commit()
    assert client.delete("/api/v1/reports/ai?device_id=SIM-001", headers=OP_HEADERS).status_code == 200
    with SessionLocal() as db:
        # Clearing the report view preserves all observations and capture sources.
        assert {r.device_id for r in db.query(TelemetryHistory).all()} == {"SIM-001", "ESP-OTHER"}


def test_history_limits_reads_without_adding_or_interpolating_samples(client):
    with SessionLocal() as db:
        for i in range(1002):
            event_id = store(db, i * 10).id
        db.commit()
    data = client.get(f"/api/v1/reports/ai/{event_id}/history?device_id=ESP-001", headers=OP_HEADERS).json()
    assert data["truncated"] and len(data["items"]) == 1000
    assert data["items"][0]["telemetry"]["timestamp_ms"] == 20


def test_snapshot_and_cursor_rollback_together_if_event_write_fails(client, monkeypatch):
    from app.db.models import TelemetryCursor
    from app.services import telemetry_service
    def fail_event(**kwargs):
        raise RuntimeError("test failure after history flush")
    monkeypatch.setattr(telemetry_service, "Event", fail_event)
    with pytest.raises(RuntimeError, match="after history flush"):
        client.post("/api/v1/telemetry", json=payload())
    with SessionLocal() as db:
        assert db.query(TelemetryHistory).count() == 0
        assert db.query(TelemetryCursor).count() == 0


def test_history_survives_database_reopen_and_respects_60s_cutoff(client):
    from app.db.database import engine
    with SessionLocal() as db:
        store(db, 1000, hr=70)
        store(db, 61000, hr=81)
        event_id = store(db, 65000, hr=82).id
        db.commit()
    engine.dispose()
    data = client.get(f"/api/v1/reports/ai/{event_id}/history?device_id=ESP-001", headers=OP_HEADERS).json()
    assert data["window_start_ms"] == 5000
    assert [item["telemetry"]["hr_bpm"] for item in data["items"]] == [81, 82]
    assert all(item["received_at"].endswith("Z") or item["received_at"].endswith("+00:00") for item in data["items"])

