"""Synthetic audits; participant data is not needed for CI."""
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pytest
from src.models import family_selection_v2 as s


def fixture():
    rng = np.random.default_rng(82); X = rng.normal(size=(180,32)); X[:,0] = np.arange(180)
    X[::9,4] = np.nan; y = np.tile([0,1],90); groups = np.repeat(np.arange(15),12)
    rows = [dict(subject_group=f'P{g}', subject_id=f'P{g}', cohort='unit', source='UNIT',
        window_id=f'W{i}', session_group=f'S{g}', recording_id=f'R{g}', segment_id='SEG',
        window_start_ms=int(g*1000000+i*1000),window_end_ms=int(g*1000000+i*1000+60000),label=int(y[i])) for i,g in enumerate(groups)]
    return X,y,rows,groups


def small_config():
    p = deepcopy(s.protocol()); p.update(outer_folds=3,inner_folds=2,repeat_seeds=[47],bootstrap_iterations=20,thresholds=[.3,.5,.7])
    p['families'] = {'logistic':[dict(name='lr',family='logistic',params={'C':1})],
        'extra':[dict(name='et',family='extra',params={'n_estimators':4,'max_depth':2,'min_samples_leaf':2})]}
    return p


def test_nested_outer_held_never_enters_any_fit_or_threshold_selection(monkeypatch,tmp_path):
    X,y,rows,groups=fixture();cfg=small_config();monkeypatch.setattr(s,'protocol',lambda:cfg)
    monkeypatch.setattr(s,'begin',lambda run:(X,y,rows,groups))
    train,held=s.group_folds(X,y,rows,groups,3,47)[0];fits=[];real_fit=s.fit
    def audited_fit(spec,x,labels,metadata,seed):
        assert not set(x[:,0]) & set(X[held,0])
        assert all(row['label']==int(label) for row,label in zip(metadata,labels))
        pipe=real_fit(spec,x,labels,metadata,seed)
        expected=np.nanmedian(x,axis=0)
        np.testing.assert_allclose(pipe.named_steps['imputer'].statistics_,expected)
        fits.append(set(x[:,0]));return pipe
    monkeypatch.setattr(s,'fit',audited_fit)
    result=s.evaluate_outer(47,0,tmp_path)
    assert len(fits)==6 and all(f<=set(X[train,0]) for f in fits)
    assert result['split_audit']['raw_time_overlap']==0
    assert result['families']['logistic']['threshold'] in cfg['thresholds']
    # Retry reads the audited checkpoint; no repeated fitting or silent overwrite.
    assert s.evaluate_outer(47,0,tmp_path)==result and len(fits)==6
    path=tmp_path/'outer/47-0.npz';path.write_bytes(b'changed')
    with pytest.raises(ValueError,match='checkpoint differs'):s.evaluate_outer(47,0,tmp_path)


def test_raw_overlap_rejected_even_when_subject_and_segment_names_differ():
    _,_,rows,groups=fixture();rows=rows[:2];groups=np.array([0,1]);rows[1]=rows[1]|dict(
        subject_group='OTHER',subject_id='OTHER',session_group='OTHER',segment_id='OTHER',recording_id=rows[0]['recording_id'])
    with pytest.raises(ValueError,match='timeline overlap'):s.audit_split(rows,groups,np.array([0]),np.array([1]))


def test_policy_replay_matches_all_shared_hysteresis_boundaries():
    contract=Path(__file__).resolve().parents[2]/'docs/contracts/alert_policy_v2.json'
    for previous,p,expected in json.loads(contract.read_text())['cases']:
        assert s.policy_tier(previous,p)==expected


def test_model_choice_is_declared_and_does_not_use_pooled_accuracy():
    assert s.choose_family({'logistic':.82,'extra':.825},.01)[0]=='logistic'
    assert s.choose_family({'logistic':.80,'extra':.82},.01)[0]=='extra'
    assert s.choose_family({'logistic':.84,'extra':.80},.01)[0]=='logistic'


def test_metrics_keep_thresholds_aligned_with_each_held_row():
    _,_,rows,_=fixture();rows=rows[:4]
    y=np.array([0,1,0,1]);p=np.array([.4,.6,.55,.8]);t=np.array([.5,.5,.6,.7])
    r=s.metrics(y,p,rows,t)
    assert r['overall']['accuracy']==1
    assert r['overall']['brier']>0
    assert r['by_cohort']['unit']['positive']==2
