import json
from app.db.database import SessionLocal, engine
from app.db.models import CaptureRun, TelemetryHistory
from app.services.capture_runs import time_windows
from conftest import OP_HEADERS
from test_ai_reports import store


def test_history_keeps_calibration_but_label_capture_excludes_it_and_survives_reopen(client):
    with SessionLocal() as db:
        store(db, 1000, state="CALIBRATING", probability=None, hr=None)
        store(db, 2000, state="UNCERTAIN", probability=None, hr=None)
        store(db, 8000, hr=85)
        db.commit()
        capture_id = db.query(CaptureRun).one().capture_id
        assert db.query(TelemetryHistory).count()==3
    engine.dispose()
    pending=client.get("/api/v1/dataset/captures/pending?device_id=ESP-001",headers=OP_HEADERS).json()
    assert pending["items"][0]["capture_id"]==capture_id
    data=client.get(f"/api/v1/dataset/captures/{capture_id}",headers=OP_HEADERS).json()
    assert [s["hr_bpm"] for s in data["samples"]]==[85]
    assert data["duration_seconds"]==0
    assert data['capture_policy']=='post-initial-calibration-v1'
    assert data["feature_version"]=="snapshot-time-windows-v2"


def test_label_retry_is_idempotent_and_conflicting_subject_is_rejected(client):
    with SessionLocal() as db:
        for i in range(8): store(db, i*1000)
        db.commit()
        capture_id=db.query(CaptureRun).one().capture_id
    assert client.post(f"/api/v1/dataset/captures/{capture_id}/close",headers=OP_HEADERS).status_code==200
    url=f"/api/v1/dataset/captures/{capture_id}/label"
    body={"subject_id":"TEST_P1","label":0,"context":"rest"}
    assert client.post(url,json=body).status_code==401
    first=client.post(url,json=body,headers=OP_HEADERS)
    assert first.status_code==200
    assert first.json()['storage']=='backend_history' and first.json()['sample_kind']=='telemetry_snapshot'
    assert 'dataset_file' not in first.json() and 'raw_file' not in first.json()
    assert client.post(url,json=body,headers=OP_HEADERS).json()==first.json()
    assert client.post(url,json=body|{"subject_id":"TEST_P2"},headers=OP_HEADERS).status_code==409
    assert client.post(url,json=body|{"label":1},headers=OP_HEADERS).status_code==422
    assert client.get("/api/v1/dataset/captures/summary",headers=OP_HEADERS).json()["completed_batches"]==1


def test_scope_change_closes_previous_capture_and_does_not_mix_people(client):
    with SessionLocal() as db:
        store(db,1000)
        store(db,2000)
        store(db,0,boot="NEW_BOOT",session="NEW_SESSION")
        db.commit()
        rows=db.query(CaptureRun).order_by(CaptureRun.id).all()
        assert [r.state for r in rows]==["READY","OPEN"]
        assert [r.sample_count for r in rows]==[2,1]


def test_windows_use_device_time_not_sixty_packet_count():
    samples=[{"timestamp_ms":i*2000} for i in range(60)]
    windows=time_windows(samples)
    assert len(windows)>1
    assert all(all(w["start_ms"]<=s["timestamp_ms"]<w["end_ms"] for s in w["samples"]) for w in windows)
    assert max(len(w["samples"]) for w in windows)<=30
