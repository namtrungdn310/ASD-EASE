import asyncio
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.schemas.ingestion import InboundTelemetry
from app.services.teacher_alert_service import TeacherAlertManager


def frame(at=70000,sequence=1,*,probability=.92,tier='HIGH',measurement='1',state='READY',grace=0):
    active=state in {'READY','GRACE'}
    evaluation=70000+(sequence-1)*10000 if active else 0
    return dict(schema_version='1.3',device_id='UNIT-DEVICE',session_id=None,timestamp_ms=at,data_origin='DEVICE',
        hr_bpm=None,gsr={'raw':1800,'delta':None},movement={'score':None,'acceleration':None,'angular_velocity':None},
        signal_quality={'method':'engineering-v2','window_ms':8000,'hr':{'score':.2,'reason':'weak_signal'},
            'gsr':{'score':1,'reason':'ok'},'acceleration':{'score':None,'reason':'unavailable'},'rotation':{'score':None,'reason':'unavailable'}},
        firmware_version='0.5.2-shared32-rr',model_version='shared_stress_all15_wesad_refit_v1',
        prediction={'state':('NORMAL' if tier=='NONE' else 'ATTENTION') if active else 'UNCERTAIN','probability':probability if active else None},
        inference={'sequence':sequence,'evaluated_at_boot_ms':evaluation,'nominal_window_ms':60000,
            'feature_version':'shared-stress-1hz-v1','policy_version':'shared-alert-v2','raw_probability':probability if active else None,
            'calibrated_probability':None,'reason_code':'PARTIAL_EVIDENCE',
            'lifecycle':{'version':3,'window_seconds':60 if active else 0,'next_inference_ms':10000 if active else 0,
                'observed_at_boot_ms':at,'window_end_boot_ms':evaluation,'tier':tier if active else 'NONE',
                'grace_remaining_ms':grace,'measurement_id':measurement,'measurement_state':state,'reset_reason':'BOOT',
                'window_start_boot_ms':max(0,evaluation-60000),'hr_measured_at_boot_ms':None,
                'probability_ppm':round(probability*1000000) if active else None,'model_class':int(probability>=.44) if active else None}})


def test_lifecycle_v3_coherence_and_old_model_class_is_not_alert_tier():
    p=frame(probability=.47,tier='NONE')
    parsed=InboundTelemetry.model_validate(p)
    assert parsed.prediction.state=='NORMAL' and parsed.inference.lifecycle.model_class==1
    for mutate in [lambda p:p['inference']['lifecycle'].update(window_seconds=0),
                   lambda p:p['inference']['lifecycle'].update(window_end_boot_ms=71000),
                   lambda p:p['inference']['lifecycle'].update(tier='MODERATE'),
                   lambda p:p['inference'].update(policy_version='shared-model-v1')]:
        bad=deepcopy(p);mutate(bad)
        with pytest.raises(ValidationError):InboundTelemetry.model_validate(bad)


def test_two_actual_inferences_not_repeated_telemetry(tmp_path):
    manager=TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager._schedule_telegram=lambda item:None
    async def observe(p):return await manager.observe_telemetry(InboundTelemetry.model_validate(p).telemetry(),boot_id='BOOT')
    async def scenario():
        for t in range(70000,81000,1000):assert await observe(frame(t)) is None
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['confirmed_high_results']==1
        # Second result 87% remains HIGH under hysteresis, no extra 10s delay.
        alert=await observe(frame(81000,2,probability=.87))
        assert alert is not None
        assert await observe(frame(82000,2,probability=.87)) is None
        await observe(frame(83000,2,state='WAITING'))
        assert not alert.student_calmed
    asyncio.run(scenario())


@pytest.mark.parametrize('probability,tier',[(.85,'MODERATE'),(.65,'NONE')])
def test_threshold_drop_cancels_pending_hold(tmp_path,probability,tier):
    manager=TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager._schedule_telegram=lambda item:None
    async def scenario():
        for t in range(70000,80000,1000):
            assert await manager.observe_telemetry(InboundTelemetry.model_validate(frame(t)).telemetry(),boot_id='BOOT') is None
        assert await manager.observe_telemetry(InboundTelemetry.model_validate(frame(80000,2,probability=probability,tier=tier)).telemetry(),boot_id='BOOT') is None
        tracker=manager.status_snapshot('UNIT-DEVICE')['tracker']
        assert tracker['high_hold_seconds']==0 and tracker['active_alert'] is None
    asyncio.run(scenario())


def test_grace_recovery_requires_new_result_and_different_measurement_never_merges(tmp_path):
    manager=TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager._schedule_telegram=lambda item:None
    async def observe(p):return await manager.observe_telemetry(InboundTelemetry.model_validate(p).telemetry(),boot_id='BOOT')
    async def scenario():
        for t in range(70000,75000,1000):await observe(frame(t))
        await observe(frame(75000,state='GRACE',grace=5200))
        for t in range(76000,80000,1000):assert await observe(frame(t)) is None
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['confirmed_high_results']==0
        assert await observe(frame(80000,2)) is None
        for t in range(81000,90000,1000):assert await observe(frame(t,2)) is None
        assert await observe(frame(90000,3,measurement='2')) is None
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['confirmed_high_results']==1
    asyncio.run(scenario())


def test_unacknowledged_alert_survives_measurement_change_and_does_not_claim_new_wearer_calmed(tmp_path):
    manager=TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager._schedule_telegram=lambda item:None
    async def scenario():
        for at in range(70000,80000,1000):await manager.observe_telemetry(InboundTelemetry.model_validate(frame(at)).telemetry(),boot_id='BOOT')
        alert=await manager.observe_telemetry(InboundTelemetry.model_validate(frame(80000,2)).telemetry(),boot_id='BOOT')
        assert alert
        await manager.observe_telemetry(InboundTelemetry.model_validate(frame(81000,state='WAITING',measurement='2')).telemetry(),boot_id='BOOT')
        tracker=manager.status_snapshot('UNIT-DEVICE')['tracker']
        assert tracker['active_alert']['alert_id']==alert.alert_id
        assert tracker['active_alert']['student_calmed'] is False
        await manager.observe_telemetry(InboundTelemetry.model_validate(frame(90000,3,measurement='2',tier='NONE',probability=.47)).telemetry(),boot_id='BOOT')
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['active_alert']['student_calmed'] is False
    asyncio.run(scenario())


def test_high_confirmation_cannot_join_results_from_two_model_versions(tmp_path):
    manager=TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager._schedule_telegram=lambda item:None
    async def observe(at,sequence,version):
        p=frame(at,sequence);p['model_version']=version
        return await manager.observe_telemetry(InboundTelemetry.model_validate(p).telemetry(),boot_id='BOOT')
    async def scenario():
        for at in range(70000,80000,1000):assert await observe(at,1,'OLD-MODEL') is None
        for at in range(80000,90000,1000):assert await observe(at,2,'shared_lr_all15_wesad_v2') is None
        alert=await observe(90000,3,'shared_lr_all15_wesad_v2')
        assert alert is not None and alert.model_version=='shared_lr_all15_wesad_v2'
    asyncio.run(scenario())
