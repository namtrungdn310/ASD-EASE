"""Behavioral safeguards; no real-person fixtures or model deployment."""
import math
import pytest
from src.feature_extraction import hr_continuation as hr


def rows(values):
    return [dict(end_ms=(i+1)*1000,hr=v,gsr_change=.1,ax=0,ay=0,az=9.8) for i,v in enumerate(values)]


def test_weights_decay_and_total_budget_are_fixed_before_model_scores():
    assert hr.weight('fixed025',1)==.25
    decay=[hr.weight('decay025',i) for i in range(1,13)]
    assert all(a>=b for a,b in zip(decay,decay[1:])) and decay[-1]==0
    assert math.isclose(sum(hr.weight('decay_budget025',i) for i in range(1,13)),.25)
    assert hr.weight('fixed025',12)==.25 and hr.weight('fixed025',12.001)==0
    with pytest.raises(ValueError):hr.weight('unknown',1)


def test_no_future_backfill_no_hold_after_expiry_and_no_fictional_valid_samples():
    values=[None,None,80]+[None]*13+[120]
    source=rows(values)
    actual=hr.continue_rows(source,'fixed025')
    assert [r['hr_for_mean'] for r in actual[:2]]==[None,None]
    assert actual[3]['hr_for_mean']==80 and actual[3]['hr_mean_weight']==.25
    assert actual[14]['hr_for_mean']==80 and actual[15]['hr_for_mean'] is None
    assert actual[16]['hr_for_mean']==120 and actual[16]['hr_mean_weight']==1
    assert [r['hr'] for r in actual]==values
    assert source==rows(values)
    prefix=hr.continue_rows(source[:8],'fixed025')
    assert prefix==actual[:8],'future observations cannot change a past hold'
    assert hr.continue_rows(rows([None]),'fixed025')[0]['hr_for_mean'] is None


def test_only_hr_mean_changes_coverage_and_variation_stay_observed():
    source=rows([80,None,None,None,120,None])
    out={v:hr.extract(hr.continue_rows(source,v),0,6000) for v in hr.VARIANTS}
    assert out['observed']['hr_mean']==100
    assert out['fixed025']['hr_mean']<100
    for variant in hr.VARIANTS[1:]:
        for name,value in out['observed'].items():
            if name!='hr_mean':assert out[variant][name]==value
        assert out[variant]['hr_observed_bins']==2
        assert out[variant]['hr_observed_ratio']==pytest.approx(2/6)
    assert hr.extract(hr.continue_rows(rows([None]*3),'fixed025'),0,3000)['hr_mean'] is None


def test_observation_clock_cannot_move_back_or_repeat():
    source=rows([80,90]);source[1]['end_ms']=source[0]['end_ms']
    with pytest.raises(ValueError,match='Nonmonotonic'):hr.continue_rows(source,'decay025')


def test_native_implementation_matches_python():
    from src.models.hr_continuation_native import verify
    result=verify()
    assert result['parity']=='PASS'
    assert result['window_comparisons']>=300


def test_wesad_transition_support_cannot_import_previous_conditions_hr():
    from src.models.hr_continuation_study import segment_inputs
    segment=dict(source='WESAD',start_ms=10000,end_ms=25000,segment_id='stress',original_interval=[10000,25000])
    recording=[dict(end_ms=i,hr=80,source='WESAD') for i in range(1000,26000,1000)]
    selected=segment_inputs(segment,recording)
    assert all(r['hr'] is None for r in selected if r['end_ms']<20000)
    assert selected[-1]['hr']==80
    held=hr.continue_rows(selected,'fixed025')
    assert all(r['hr_for_mean'] is None for r in held if r['end_ms']<20000)


def test_alert_replay_preserves_hysteresis_and_resets_at_time_gap():
    import numpy as np
    from src.models.hr_continuation_study import false_high
    timeline=[dict(source='DEVICE',subject_id='person',recording_id='session',
                   segment_id='condition',window_end_ms=t) for t in (60000,70000,80000,90000,110000)]
    # HIGH at 90%, remains HIGH at 86%, drops at 85%, then normal at 65%.
    # The gap before 87% resets state: it becomes MODERATE, not HIGH.
    assert false_high(np.zeros(5),np.array([.90,.86,.85,.65,.87]),timeline)==pytest.approx(2/5)
