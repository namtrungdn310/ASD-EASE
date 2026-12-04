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


def test_calendar_ten_second_labels_keep_exact_tail_and_unlabeled_gaps(client):
    with SessionLocal() as db:
        for second in range(37):
            store(db,60123+second*1000)
        db.commit()
        capture_id=db.query(CaptureRun).one().capture_id
    url=f'/api/v1/dataset/captures/{capture_id}'
    assert client.post(url+'/close',headers=OP_HEADERS).status_code==200
    # First two 10s rows are merged; 20-30s is unselected; the last row is 30-36s.
    intervals=[{'start_ms':60123,'end_ms':80123,'label':0,'context':'rest'},
               {'start_ms':90123,'end_ms':96124,'label':1,'context':'stress_mild'}]
    body={'subject_id':'CALENDAR_PERSON','label':0,'context':'rest','intervals':intervals}
    response=client.post(url+'/label',headers=OP_HEADERS,json=body)
    assert response.status_code==200,response.text
    assert client.post(url+'/label',headers=OP_HEADERS,json=body).json()==response.json()
    revisions=client.get(url+'/annotations',headers=OP_HEADERS).json()['revisions']
    assert revisions[-1]['intervals']==intervals
    summary=client.get('/api/v1/dataset/captures/summary',headers=OP_HEADERS).json()
    assert summary['previous_batch']['label'] is None
    from app.services.capture_runs import annotated_windows,run_samples,get_run
    with SessionLocal() as db:
        raw=run_samples(db,get_run(db,capture_id))
        times=[s['timestamp_ms'] for s in raw if any(p['start_ms']<=s['timestamp_ms']<p['end_ms'] for p in intervals)]
        assert 96123 in times
        assert not any(80123<=at<90123 for at in times)
        # Annotation is retained, but short fragments cannot invent a 60s training window.
        assert annotated_windows(raw,intervals)==[]
