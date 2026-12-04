import asyncio
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.schemas.ingestion import InboundTelemetry
from app.services.teacher_alert_service import TeacherAlertManager


def test_alert_peak_is_live_scoped_durable_and_does_not_undo_ack(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.database import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'peak.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    manager = TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager.bind_storage(factory)
    delivered = []
    manager._schedule_telegram = lambda item: delivered.append(item.alert_id)

    async def observe(at, seq, probability=.92, **kwargs):
        return await manager.observe_telemetry(
            InboundTelemetry.model_validate(frame(at, seq, probability=probability, **kwargs)).telemetry(), boot_id='BOOT')

    async def scenario():
        for at in range(70000, 81000, 1000):
            await observe(at, 1 if at < 80000 else 2)
        alert = manager.status_snapshot('UNIT-DEVICE')['tracker']['active_alert']
        alert_id, triggered = alert['alert_id'], alert['triggered_at']
        delivery_count = len(delivered)
        assert delivery_count > 0
        for at in range(81000, 90000, 1000):
            await observe(at, 2)
        assert await observe(90000, 3, .98) is None
        peak = manager.status_snapshot('UNIT-DEVICE')['tracker']['active_alert']
        assert peak['alert_id'] == alert_id and peak['triggered_at'] == triggered
        assert peak['probability'] == .92 and peak['peak_probability'] == .98
        assert peak['peak_timestamp_ms'] == 90000 and peak['peak_at'] != triggered
        manager.acknowledge_alert(alert_id, acknowledged_by='Laptop')
        for at in range(91000, 100000, 1000):
            await observe(at, 3, .98)
        await observe(100000, 4, .99)
        acknowledged = manager.status_snapshot('UNIT-DEVICE')['tracker']['active_alert']
        assert acknowledged['acknowledged'] and acknowledged['acknowledged_by'] == 'Laptop'
        assert acknowledged['peak_probability'] == .99
        peak_at = acknowledged['peak_at']
        # Grace retains old probabilities; even an apparently higher one is not a new peak.
        await observe(101000, 4, 1, state='GRACE', grace=4000)
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['active_alert']['peak_at'] == peak_at
        restarted = TeacherAlertManager(config_path=tmp_path/'unused.json')
        restarted.bind_storage(factory)
        saved = restarted.find_alert(alert_id).to_dict()
        assert saved['acknowledged'] and saved['peak_probability'] == .99 and saved['peak_at'] == peak_at
        await restarted.observe_telemetry(InboundTelemetry.model_validate(frame(110000, 5, probability=1)).telemetry(), boot_id='BOOT')
        resumed = restarted.find_alert(alert_id).to_dict()
        assert resumed['peak_probability'] == 1 and resumed['acknowledged']
        assert resumed['triggered_at'] == triggered
        # A different measurement must not overwrite the old peak or revive its ACK.
        await restarted.observe_telemetry(InboundTelemetry.model_validate(frame(111000, 5, probability=1, measurement='NEXT')).telemetry(), boot_id='BOOT')
        assert restarted.find_alert(alert_id).peak_probability == 1
        assert len(delivered) == delivery_count  # Peak updates never schedule another delivery.

    try:
        asyncio.run(scenario())
    finally:
        engine.dispose()


def test_legacy_alert_peak_falls_back_without_fabricating_a_new_time():
    from app.services.teacher_alert_service import TeacherAlertItem
    item = TeacherAlertItem('OLD', 'DEV', None, 'LIVE_AI', '2026-12-05T00:00:00Z', 10000,
        .95, 10, None, None, None)
    assert item.to_dict()['peak_probability'] == .95
    assert item.to_dict()['peak_at'] == item.triggered_at


def test_pending_support_survives_grace_new_measurement_restart_and_ack_storage_failure(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.database import Base
    from app.services import teacher_alert_service as service

    engine = create_engine(f"sqlite:///{tmp_path / 'pending.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    manager = TeacherAlertManager(config_path=tmp_path / 'unused.json')
    manager.bind_storage(factory)
    manager._schedule_telegram = lambda item: None

    async def scenario():
        for at in range(70000, 81000, 1000):
            await manager.observe_telemetry(InboundTelemetry.model_validate(
                frame(at, 1 if at < 80000 else 2)).telemetry(), boot_id='BOOT')
        pending = manager.status_snapshot('UNIT-DEVICE')['pending_alert']
        assert pending is not None and not pending['acknowledged']
        alert_id = pending['alert_id']
        for payload in [frame(81000, 2, state='GRACE', grace=5000),
                        frame(87000, 2, state='WAITING'),
                        frame(88000, 2, state='WARMING', measurement='NEXT')]:
            await manager.observe_telemetry(InboundTelemetry.model_validate(payload).telemetry(), boot_id='BOOT')
            assert manager.status_snapshot('UNIT-DEVICE')['pending_alert']['alert_id'] == alert_id
        # A capped list for the feed must never erase a still-actionable support request.
        monkeypatch.setattr(service, 'MAX_RECENT_ALERTS', 1)
        manager._record_alert(tracker=manager._tracker('OTHER'), source='TEST', ts_ms=1, prob=.99, hold_seconds=10)
        assert manager.status_snapshot('UNIT-DEVICE')['recent_alerts'] == []
        assert manager.status_snapshot('OTHER')['pending_alert'] is None
        restarted = TeacherAlertManager(config_path=tmp_path / 'unused.json')
        restarted.bind_storage(factory)
        assert restarted.status_snapshot('UNIT-DEVICE')['pending_alert']['alert_id'] == alert_id
        assert restarted.status_snapshot('UNIT-DEVICE')['tracker']['high_hold_seconds'] == 0
        commit = restarted._commit_records
        def fail(records):
            raise RuntimeError('simulated database unavailable')
        monkeypatch.setattr(restarted, '_commit_records', fail)
        with pytest.raises(RuntimeError):
            restarted.acknowledge_alert(alert_id, acknowledged_by='Laptop')
        assert restarted.status_snapshot('UNIT-DEVICE')['pending_alert']['acknowledged'] is False
        monkeypatch.setattr(restarted, '_commit_records', commit)
        acknowledged = restarted.acknowledge_alert(alert_id, acknowledged_by='Mobile')
        assert acknowledged.acknowledged and acknowledged.acknowledged_by == 'Mobile'
        assert restarted.status_snapshot('UNIT-DEVICE')['pending_alert'] is None
        after_ack = TeacherAlertManager(config_path=tmp_path / 'unused.json')
        after_ack.bind_storage(factory)
        assert after_ack.status_snapshot('UNIT-DEVICE')['pending_alert'] is None
        assert after_ack.find_alert(alert_id).acknowledged

    try:
        asyncio.run(scenario())
    finally:
        engine.dispose()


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


@pytest.mark.parametrize('second_arrival', [80005, 80020])
def test_ten_second_windows_do_not_wait_an_extra_inference_due_to_scheduler_jitter(tmp_path, second_arrival):
    manager = TeacherAlertManager(config_path=tmp_path/'unused.json')
    manager._schedule_telegram = lambda item: None

    async def observe(at, sequence):
        payload = frame(at, sequence)
        # Window ends are exactly 10 s apart. Compute scheduling varies by 3 ms.
        payload['inference']['evaluated_at_boot_ms'] = 70007 if sequence == 1 else 80004
        return await manager.observe_telemetry(InboundTelemetry.model_validate(payload).telemetry(), boot_id='BOOT')

    async def scenario():
        for at in range(71000, 80000, 1000):
            assert await observe(at, 1) is None
        assert await observe(79999, 1) is None
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['high_hold_seconds'] < 10
        alert = await observe(second_arrival, 2)
        if second_arrival < 80007:
            assert alert is None  # Never alert before the actual 10 s hold.
            alert = await observe(81000, 2)  # Same completed result, not a third inference.
        assert alert is not None
        assert manager.status_snapshot('UNIT-DEVICE')['tracker']['confirmed_high_results'] == 2
        assert await observe(82000, 2) is None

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
