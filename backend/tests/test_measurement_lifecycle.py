"""Measurement lifecycle, separate from whether a browser subscribes to live."""
import asyncio
from copy import deepcopy

import pytest
from pydantic import ValidationError
from app.schemas.ingestion import InboundTelemetry
from app.services.teacher_alert_service import TeacherAlertManager


def packet(timestamp=70000, *, grace=0, state='ATTENTION', probability=.95, sequence=1):
    return {
        'schema_version':'1.3','device_id':'ESP32-001','session_id':None,'timestamp_ms':timestamp,
        'data_origin':'DEVICE','hr_bpm':None,'gsr':{'raw':1800,'delta':None},
        'movement':{'score':None,'acceleration':None,'angular_velocity':None},
        'signal_quality':{'method':'engineering-v2','window_ms':8000,
            'hr':{'score':0,'reason':'no_contact'},'gsr':{'score':.7,'reason':'ok'},
            'acceleration':{'score':None,'reason':'unavailable'},'rotation':{'score':None,'reason':'unavailable'}},
        'prediction':{'state':state,'probability':probability},
        'firmware_version':'0.5.1-shared32-rr','model_version':'shared_stress_all15_wesad_refit_v1',
        'inference':{'sequence':sequence,'evaluated_at_boot_ms':70000 if sequence else 0,
            'nominal_window_ms':60000,'feature_version':'shared-stress-1hz-v1','policy_version':'shared-model-v1',
            'raw_probability':probability,'calibrated_probability':None,'reason_code':'PARTIAL_EVIDENCE',
            'lifecycle':{'version':2,'window_seconds':60 if sequence else 0,
                'next_inference_ms':10000 if sequence else 0,'observed_at_boot_ms':timestamp,
                'window_end_boot_ms':70000 if sequence else 0,'tier':'HIGH' if probability else 'NONE',
                'grace_remaining_ms':grace}},
    }


def test_v2_waiting_and_grace_roundtrip_keep_versions_separate():
    waiting=packet(state='UNCERTAIN',probability=None,sequence=0)
    result=InboundTelemetry.model_validate(waiting).telemetry().model_dump(mode='json')
    assert result['prediction']['probability'] is None
    assert result['inference']['lifecycle']['version']==2
    assert result['inference']['lifecycle']['grace_remaining_ms']==0
    old=deepcopy(waiting);old['inference']['lifecycle']['version']=1
    del old['inference']['lifecycle']['grace_remaining_ms']
    result=InboundTelemetry.model_validate(old).telemetry().model_dump(mode='json')
    assert 'grace_remaining_ms' not in result['inference']['lifecycle']


@pytest.mark.parametrize('value',[-1,5201,True,2.5,None])
def test_grace_is_a_bounded_integer_not_a_forged_timer(value):
    bad=packet();bad['inference']['lifecycle']['grace_remaining_ms']=value
    with pytest.raises(ValidationError):InboundTelemetry.model_validate(bad)


def test_held_prediction_during_grace_never_triggers_teacher_alert(tmp_path):
    manager=TeacherAlertManager(config_path=tmp_path/'telegram.json')
    async def observe(timestamp,grace=0):
        return await manager.observe_telemetry(InboundTelemetry.model_validate(packet(timestamp,grace=grace)).telemetry())
    async def scenario():
        for timestamp in range(70000,80000,1000):assert await observe(timestamp) is None
        assert manager.status_snapshot('ESP32-001')['tracker']['high_hold_seconds']==9
        for timestamp,grace in [(80000,5200),(81000,4200),(84000,1200)]:
            assert await observe(timestamp,grace) is None
        assert manager.status_snapshot('ESP32-001')['tracker']['high_hold_seconds']==0
        for timestamp in range(85000,95000,1000):assert await observe(timestamp) is None
        assert await observe(95000) is not None
    asyncio.run(scenario())
