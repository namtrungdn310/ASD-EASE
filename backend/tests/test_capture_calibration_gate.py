import json

from app.db.database import SessionLocal, engine
from app.db.models import CaptureRun, TelemetryHistory
from app.schemas.ingestion import InboundTelemetry
from app.services.capture_runs import run_samples
from app.services.telemetry_service import persist_telemetry
from conftest import OP_HEADERS
from test_lifecycle_v3 import frame


def sample(db, at, state='READY', seconds=60, measurement='1', reason='BOOT', boot='BOOT-A', model=None):
    active=state in {'READY','GRACE'}
    value=frame(at,state=state,measurement=measurement,grace=5200 if state=='GRACE' else 0)
    life=value['inference']['lifecycle']
    end=at//10000*10000 if active else 0
    value['inference']['evaluated_at_boot_ms']=end
    life.update(window_end_boot_ms=end,window_start_boot_ms=max(0,end-60000),window_seconds=seconds,
                next_inference_ms=0 if state=='WAITING' else max(0,(60-seconds)*1000),reset_reason=reason)
    if not active:value['prediction']['state']='CALIBRATING' if state in {'WARMING','WAITING_HR'} else 'UNCERTAIN'
    if model:value['model_version']=model
    persist_telemetry(db,InboundTelemetry.model_validate(value).telemetry(),commit=False,boot_id=boot)
    db.flush()


def test_reset_with_twenty_seconds_left_cannot_open_capture_early(client):
    with SessionLocal() as db:
        sample(db,10000,'WARMING',10)
        sample(db,40000,'WARMING',40)
        sample(db,41000,'WAITING',0,'2','OPERATOR')
        sample(db,60000,'WARMING',19,'2','OPERATOR')
        sample(db,99000,'WARMING',58,'2','OPERATOR')
        assert db.query(CaptureRun).count()==0
        sample(db,101000,measurement='2',reason='OPERATOR')
        run=db.query(CaptureRun).one()
        assert run.started_ms==101000 and run.sample_count==1
        assert json.loads(run.metadata_json)['initial_calibration_confirmed_at_boot_ms']==101000
        assert db.query(TelemetryHistory).count()==6


def test_completed_initial_gate_survives_operator_reset_and_backend_restart(client):
    with SessionLocal() as db:
        sample(db,60000);sample(db,61000)
        sample(db,62000,'WAITING',0,'2','OPERATOR');db.commit()
    engine.dispose()
    with SessionLocal() as db:
        sample(db,63000,'WARMING',1,'2','OPERATOR')
        sample(db,64000,'WARMING',2,'2','OPERATOR');db.commit()
        runs=db.query(CaptureRun).order_by(CaptureRun.id).all()
        assert [r.state for r in runs]==['READY','OPEN']
        assert json.loads(runs[0].metadata_json)['completion_reason']=='STREAM_CHANGED'
        assert [r.sample_count for r in runs]==[2,2]
        assert [s['timestamp_ms'] for s in run_samples(db,runs[1])]==[63000,64000]
        assert json.loads(runs[0].metadata_json)['wear_episode_id']==json.loads(runs[1].metadata_json)['wear_episode_id']


def test_grace_pauses_samples_recovery_keeps_run_and_expiry_finishes_it(client):
    with SessionLocal() as db:
        sample(db,60000)
        sample(db,61000,'GRACE');sample(db,65000)
        sample(db,66000,'GRACE')
        run=db.query(CaptureRun).one()
        assert run.state=='OPEN' and run.sample_count==2
        assert 'completion_reason' not in json.loads(run.metadata_json)
        assert [s['timestamp_ms'] for s in run_samples(db,run)]==[60000,65000]
        sample(db,71200,'WAITING',0,'2','WEAR_LOST');db.commit()
        assert run.state=='READY' and run.ended_ms==65000
        assert json.loads(run.metadata_json)['completion_reason']=='WEAR_LOST'
        assert db.query(TelemetryHistory).count()==5
        sample(db,72000,'WARMING',1,'2','WEAR_LOST');assert db.query(CaptureRun).count()==1
        sample(db,132000,measurement='2',reason='WEAR_LOST');db.commit()
        assert db.query(CaptureRun).count()==2


def test_missing_hr_is_not_an_extra_gate_after_sixty_seconds(client):
    with SessionLocal() as db:
        sample(db,59000,'WARMING',59)
        sample(db,60000,'WAITING_HR',60)
        sample(db,61000,'WAITING_HR',60);db.commit()
        run=db.query(CaptureRun).one()
        samples=run_samples(db,run)
        assert len(samples)==2 and all(s['hr_bpm'] is None and s['gsr_raw']==1800 for s in samples)


def test_new_boot_or_model_does_not_reuse_the_previous_gate(client):
    with SessionLocal() as db:
        sample(db,60000)
        sample(db,1000,'WARMING',1,boot='BOOT-B');assert db.query(CaptureRun).count()==1
        assert db.query(CaptureRun).one().state=='READY'
        assert json.loads(db.query(CaptureRun).one().metadata_json)['completion_reason']=='STREAM_CHANGED'
        sample(db,61000,boot='BOOT-B')
        sample(db,62000,'WARMING',1,boot='BOOT-B',model='NEW-MODEL')
        assert db.query(CaptureRun).filter(CaptureRun.state=='OPEN').count()==0


def test_new_subject_gate_label_and_export_are_post_calibration_and_keep_identity(client):
    with SessionLocal() as db:
        sample(db,60000)
        sample(db,61000,'WAITING',0,'2','NEW_SUBJECT')
        sample(db,110000,'WARMING',49,'2','NEW_SUBJECT')
        assert db.query(CaptureRun).count()==1
        sample(db,121000,measurement='2',reason='NEW_SUBJECT')
        sample(db,122000,measurement='2',reason='NEW_SUBJECT')
        sample(db,123000,'GRACE',measurement='2',reason='NEW_SUBJECT')
        sample(db,128200,'WAITING',0,'3','WEAR_LOST');db.commit()
        run=db.query(CaptureRun).order_by(CaptureRun.id.desc()).first();capture=run.capture_id
    body={'subject_id':'MANUALLY-CHOSEN','label':0,'context':'rest'}
    response=client.post(f'/api/v1/dataset/captures/{capture}/label',headers=OP_HEADERS,json=body)
    assert response.status_code==200,response.text
    items=client.get('/api/v1/dataset/captures/export?include_imports=false',headers=OP_HEADERS).json()['items']
    assert len(items)==1 and items[0]['subject_id']=='MANUALLY-CHOSEN'
    assert [s['timestamp_ms'] for s in items[0]['samples']]==[121000,122000]
    assert items[0]['metadata']['capture_policy']=='post-initial-calibration-v1'
    assert client.post('/api/v1/dataset/captures/import',headers=OP_HEADERS,json=items[0]).json()['duplicate']


def test_legacy_calibrating_after_no_contact_still_finishes_after_grace(client):
    with SessionLocal() as db:
        for at in [60000,61000,66200]:
            value=frame(at);value['schema_version']='1.2';value.pop('inference')
            if at>60000:
                value['prediction']={'state':'CALIBRATING','probability':None}
                value['signal_quality']['hr']={'score':0,'reason':'no_contact'}
            persist_telemetry(db,InboundTelemetry.model_validate(value).telemetry(),commit=False,boot_id='LEGACY')
            db.flush()
        run=db.query(CaptureRun).one()
        assert run.state=='READY' and run.sample_count==1
        assert [s['timestamp_ms'] for s in run_samples(db,run)]==[60000]
        assert db.query(TelemetryHistory).count()==3


def test_hr_expiry_after_grace_marks_the_finished_capture_for_labeling(client):
    with SessionLocal() as db:
        sample(db,60000)
        sample(db,61000,'GRACE')
        run=db.query(CaptureRun).one()
        assert run.state=='OPEN'
        sample(db,66200,'WAITING',0,'2','HR_EXPIRED');db.commit()
        assert run.state=='READY'
        assert json.loads(run.metadata_json)['completion_reason']=='HR_EXPIRED'
        assert run.sample_count==1


def test_reboot_does_not_inherit_a_stale_wear_lost_reason(client):
    with SessionLocal() as db:
        sample(db,60000,reason='WEAR_LOST')
        sample(db,1000,'WAITING',0,'2','WEAR_LOST',boot='BOOT-B');db.commit()
        run=db.query(CaptureRun).one()
        assert run.state=='READY'
        assert json.loads(run.metadata_json)['completion_reason']=='STREAM_CHANGED'
