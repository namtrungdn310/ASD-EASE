"""Development-only ablation tests; no real participant exports required."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from src.models import ablation_study_v2 as a
from src.models import shared_stress_study as v1


def test_feature_sets_have_ordered_32_29_22_columns_without_metadata():
    sets = a.feature_sets()
    assert [v['count'] for v in sets.values()] == [32,29,22]
    for value in sets.values():
        assert value['feature_names'] == [v1.FEATURES[i] for i in value['indices']]
        assert set(value['feature_names']).isdisjoint({'label','subject_id','cohort','session_id'})
    assert {'hr_observed_bins','hr_observed_ratio','gsr_change_observed_ratio'}.isdisjoint(sets['B_no_direct_availability29']['feature_names'])


def test_historical_test_rejected_before_source_loader_or_plan_access(monkeypatch,tmp_path):
    def forbidden(*args,**kwargs):raise AssertionError('No source should be read')
    monkeypatch.setattr(v1,'load_partition',forbidden)
    monkeypatch.setattr(a,'check_run',forbidden)
    with pytest.raises(ValueError,match='forbidden'):a.load_development('test',tmp_path)


def test_unknown_config_or_feature_set_cannot_enter_fitting():
    spec=copy.deepcopy(v1.specifications()[1]);spec['params']['C']=9999
    with pytest.raises(ValueError,match='predeclared'):a.validate_spec('A_reference32',spec)
    with pytest.raises(ValueError,match='Unknown feature'):a.validate_spec('not-registered',v1.specifications()[0])


@pytest.fixture
def fixture_run(monkeypatch,tmp_path):
    rng=np.random.default_rng(901)
    X=rng.normal(size=(88,32));X[::7,5]=np.nan
    y=np.tile([0,1],44)
    rows=[dict(window_id='S'+str(i),source='FIXTURE',subject_id=str(i//8),subject_group='P'+str(i//8),
        cohort='fixture',session_group='SESSION'+str(i//8),recording_id='SESSION'+str(i//8),
        segment_id='SEG',label=int(y[i]),window_start_ms=i*1000,window_end_ms=i*1000+60000) for i in range(88)]
    source=tmp_path/'source';split=tmp_path/'split';source.mkdir();split.mkdir()
    for path in (source/'plan.json',source/'selection.lock.json',split/'manifest.json'):path.write_text('{}')
    specs=[dict(name='lr_fixture',family='logistic',params={'C':.3}),
           dict(name='extra_d5',family='extra',params={'n_estimators':4,'max_depth':3,'min_samples_leaf':3})]
    seen=[]
    def loader(name,*args):
        assert name in ('train','validation');seen.append(name)
        return (X.copy(),y.copy(),copy.deepcopy(rows)) if name=='train' else (X[:24].copy()+.1,y[:24].copy(),copy.deepcopy(rows[:24]))
    monkeypatch.setattr(v1,'RUN',source);monkeypatch.setattr(v1,'SPLIT',split)
    monkeypatch.setattr(v1,'verify_lock',lambda *args:{})
    monkeypatch.setattr(v1,'check_run',lambda *args:{})
    monkeypatch.setattr(v1,'load_partition',loader)
    monkeypatch.setattr(v1,'specifications',lambda:copy.deepcopy(specs))
    run=tmp_path/'v2'
    plan=a.begin_run(run)
    return run,plan,specs,X,y,rows,seen


def test_identical_group_folds_and_train_only_preprocessing_for_all_subsets(fixture_run):
    run,plan,specs,*_=fixture_run
    reports=[]
    for subset in a.feature_sets():reports.append(a.cv_candidate(subset,specs[0],run))
    assert [r['fold_reports'] for r in reports].count(reports[0]['fold_reports'])==3
    for report in reports:
        assert not report['historical_test_loaded'] and not report['validation_used_in_fit']
        assert report['exact_score']['floating_sum_order_used_for_ranking'] is False
        for fold in report['fold_reports']:
            assert not set(fold['train_groups'])&set(fold['held_groups'])
            assert fold['preprocessing_fit_rows']==fold['train_rows'] and not fold['held_used_for_fit']


def test_full_development_export_missing_values_excluded_columns_and_lock(fixture_run):
    run,plan,specs,X,y,rows,seen=fixture_run
    for subset in a.feature_sets():
        for spec in specs:a.cv_candidate(subset,spec,run)
        for winner in a.family_winners(subset,run):
            result=a.fit_family(subset,winner,run)
            assert result['fit_partition']=='train' and result['fit_rows']==88
            assert not result['validation_used_for_fit'] and not result['test_loaded']
    bundle=a.load_bundle('B_no_direct_availability29','extra_d5',run)
    # Forest parallel reduction order is not bitwise deterministic. Check the
    # selected-column invariant on a single-thread copy, then bound that copy
    # against the actual parallel evaluator without changing the frozen recipe.
    deterministic=copy.deepcopy(bundle)
    deterministic['pipeline'].set_params(model__n_jobs=1)
    original=a.predict_bundle(deterministic,X)
    mutated=X.copy()
    for name in a.feature_sets()['B_no_direct_availability29']['excluded']:
        mutated[:,list(v1.FEATURES).index(name)]=1e9
    assert np.array_equal(original,a.predict_bundle(deterministic,mutated))
    parallel=a.predict_bundle(bundle,mutated)
    np.testing.assert_allclose(original,parallel,rtol=0,atol=1e-12)
    assert np.array_equal(original >= .44,parallel >= .44)
    with pytest.raises(ValueError,match='32-column'):a.predict_bundle(bundle,X[:,:29])
    assert len(a.validation_table(run))==6
    assert len(a.controlled_extra_table(run))==6
    lock=a.select_development_candidate(run)
    assert not lock['old_test_scored'] and not lock['deployment_ready']
    assert lock['status']=='DEVELOPMENT_SELECTION_ONLY_NEEDS_NEW_HOLDOUT'
    assert a.select_development_candidate(run)==lock
    assert set(seen)=={'train','validation'}
    chosen=run/'finalists'/lock['selected_feature_set']/lock['selected_model']/'model.joblib'
    chosen.write_bytes(chosen.read_bytes()+b'corruption')
    with pytest.raises(ValueError,match='evidence changed'):a.verify_selection(run)


def test_plan_and_oof_tampering_are_rejected(fixture_run):
    run,plan,specs,*_=fixture_run
    report=a.cv_candidate('A_reference32',specs[0],run)
    oof=run/'cv/A_reference32'/specs[0]['name']/'oof.npy'
    oof.write_bytes(b'corrupted')
    with pytest.raises(ValueError,match='OOF cache'):a.cv_candidate('A_reference32',specs[0],run)
    (run/'folds.json').write_text('[]')
    with pytest.raises(ValueError,match='folds changed'):a.check_run(run)
