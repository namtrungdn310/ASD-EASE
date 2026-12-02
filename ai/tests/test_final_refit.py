"""Final-fit lifecycle tests use synthetic arrays, never participant data."""
import copy

import numpy as np
import pytest

from src.models import final_refit as f
from src.models import shared_stress_study as s


@pytest.fixture
def inputs():
    rng = np.random.default_rng(51)
    X = rng.normal(size=(96,32)); X[::5,2] = np.nan
    y = (X[:,0]+.4*X[:,1]>0).astype(int)
    rows = [dict(label=int(y[i]), window_id=f'W{i}', subject_group=f'P{i//12}',
        original_partition=('train' if i<48 else 'validation' if i<72 else 'test')) for i in range(len(y))]
    chosen = {'feature_names':list(s.FEATURES), 'threshold':.44, 'calibration':None,
        'spec':dict(name='fixture',family='extra',params=dict(n_estimators=3,max_depth=3,min_samples_leaf=3))}
    return X,y,rows,chosen


def test_all_rows_fit_medians_and_fixed_threshold_without_reporting_accuracy(inputs):
    X,y,rows,chosen = inputs
    before=X.copy(); metadata=copy.deepcopy(rows)
    bundle=f.refit_bundle(X,y,rows,chosen)
    np.testing.assert_allclose(bundle['pipeline'].named_steps['imputer'].statistics_,np.nanmedian(X,axis=0))
    np.testing.assert_array_equal(X,before); assert rows==metadata
    assert bundle['threshold']==.44 and bundle['calibration'] is None
    assert bundle['pipeline'].named_steps['model'].n_jobs==1
    assert bundle['historical_test_consumed_for_fit'] and not bundle['independent_test_available']
    assert np.isfinite(s.predict_bundle(bundle,np.vstack((X,np.full((1,32),np.nan))))).all()


@pytest.mark.parametrize('fault',['shape','column_order','label_alignment','one_class','calibration'])
def test_wrong_schema_or_unselected_calibration_is_rejected(inputs,fault):
    X,y,rows,chosen=copy.deepcopy(inputs)
    if fault=='shape':X=X[:,:31]
    elif fault=='column_order':chosen['feature_names'].reverse()
    elif fault=='label_alignment':rows[0]['label']=1-rows[0]['label']
    elif fault=='one_class':y[:]=0
    else:chosen['calibration']={'slope':1,'intercept':0}
    with pytest.raises(ValueError):f.refit_bundle(X,y,rows,chosen)


def test_refit_is_locked_and_rerun_uses_cache_without_fitting_again(inputs,monkeypatch,tmp_path):
    X,y,rows,chosen=inputs
    s.write_json(tmp_path/'plan.json',{'selection':chosen})
    monkeypatch.setattr(f,'check_plan',lambda run:{'selection':chosen})
    monkeypatch.setattr(f,'load_all',lambda:(X,y,rows))
    lock=f.fit_all(tmp_path)
    report=s.read_json(tmp_path/'refit_report.json')
    assert report['rows_fitted']==96
    assert report['original_partition_counts']==dict(train=48,validation=24,test=24)
    assert not report['new_threshold_search'] and not report['accuracy_on_training_data_reported']
    assert not report['independent_accuracy_claim'] and not lock['independent_test_available']
    monkeypatch.setattr(f,'refit_bundle',lambda *args:pytest.fail('Locked run must not fit twice'))
    assert f.fit_all(tmp_path)==lock
    assert f.load_model(tmp_path)['threshold']==.44
    (tmp_path/'model.joblib').write_bytes(b'changed')
    with pytest.raises(ValueError,match='artifact changed'):f.verify_refit(tmp_path)


def test_interrupted_refit_is_preserved(inputs,monkeypatch,tmp_path):
    monkeypatch.setattr(f,'check_plan',lambda run:{'selection':inputs[3]})
    (tmp_path/'model.joblib').write_bytes(b'incomplete')
    with pytest.raises(ValueError,match='Interrupted'):f.fit_all(tmp_path)
    assert (tmp_path/'model.joblib').read_bytes()==b'incomplete'
