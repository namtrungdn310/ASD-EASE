"""Synthetic-only tests; explanations are not physiological or causal claims."""
import copy
import io
import joblib
import numpy as np
import pytest

from src.models import transfer_diagnostics as d
from src.models import shared_stress_study as study
from src.feature_extraction import shared_projection as p


def observations(times, values):
    rows = p.relative_gsr(p.combine_channels({'gsr':p.bin_channel(times,values)}))
    return [dict(source='DEVICE',subject_id='FIXTURE',recording_id='R',segment_id='1',**r) for r in rows]


def test_baseline_trace_matches_frozen_projection_and_does_not_use_labels():
    rows = observations(np.arange(8)*1000,[100,110,120,130,140,145,150,155])
    events, count = d.trace_baselines(iter(rows))
    assert count==8 and len(events)==1
    assert events[0]['baseline']==120 and events[0]['ready_at_ms']==5000
    altered=copy.deepcopy(rows)
    for row in altered: row['label']=1; row['context']='synthetic'
    assert d.trace_baselines(altered)==(events,count)


def test_baseline_trace_preserves_missing_period_and_resets_after_long_gap():
    rows = observations([0,1000,2000,3000,4000,40000,41000,42000,43000,44000],
                        [100]*5+[200]*5)
    events, count = d.trace_baselines(rows)
    assert count==45 and [e['baseline'] for e in events]==[100,200]
    assert events[1]['ready_at_ms']==45000


def test_baseline_trace_detects_wrong_stored_relative_value():
    rows=observations(np.arange(6)*1000,[100]*5+[130])
    rows[-1]['gsr_change']=.9
    with pytest.raises(ValueError,match='differs from replay'):d.trace_baselines(rows)


def test_exact_forest_probability_decomposition_is_read_only():
    rng=np.random.default_rng(71)
    X=rng.normal(size=(90,32));X[::6,4]=np.nan
    y=(X[:,0]+X[:,1]>0).astype(int)
    spec=dict(name='fixture',family='extra',params=dict(n_estimators=8,max_depth=3,min_samples_leaf=3))
    pipe=study.estimator(spec)
    with study.threadpool_limits(limits=2):pipe.fit(X,y)
    bundle={'pipeline':pipe,'calibration':None,'threshold':.5}
    before=io.BytesIO();joblib.dump(pipe,before)
    selected=X[0:1].copy()
    frame, summary=d.path_contributions(bundle,selected)
    assert summary['reconstruction_error']<2e-12
    assert summary['root_probability']+frame.probability_change.sum()==pytest.approx(study.probability(pipe,selected)[0])
    assert not summary['causal_explanation']
    after=io.BytesIO();joblib.dump(pipe,after)
    assert before.getvalue()==after.getvalue()
    assert np.array_equal(selected,X[0:1],equal_nan=True)


def test_quantile_reference_uses_train_only(monkeypatch):
    train=np.tile(np.arange(12)[:,None],(1,32)).astype(float)
    def loader(name,run):
        X=train if name=='train' else train+1000
        cohort='wesad' if name!='test' else 'field'
        rows=[dict(cohort=cohort,subject_group=str(i//6),subject_id=str(i//6)) for i in range(12)]
        return X,np.tile([0,1],6),rows
    monkeypatch.setattr(study,'load_partition',loader)
    table,_=d.distribution_tables({'run':'fixture'})
    assert table[table.partition=='train']['median'].eq(5.5).all()
    assert table[table.partition=='test']['outside_train_p01_p99_fraction'].eq(1.).all()


def test_diagnostics_do_not_open_a_never_evaluated_test(monkeypatch,tmp_path):
    monkeypatch.setattr(study,'verify_lock',lambda run:{'selected':'fixture'})
    with pytest.raises(ValueError,match='already evaluated'):d.diagnostic_context(tmp_path)


def test_pooled_two_labels_do_not_imply_within_person_label_pairs(monkeypatch):
    def loader(name,run):
        return None,None,[dict(cohort='field',subject_id='A',label=0),dict(cohort='field',subject_id='B',label=1)]
    monkeypatch.setattr(study,'load_partition',loader)
    table=d.paired_label_support({'run':'fixture'})
    assert table.people.eq(2).all() and table.people_with_both_labels.eq(0).all()
    assert table.people_with_stress.eq(1).all()
