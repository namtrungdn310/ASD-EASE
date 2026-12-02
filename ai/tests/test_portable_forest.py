"""Native numeric export tests; synthetic vectors only."""
import numpy as np
import pytest
from src.models import portable_forest as p
from src.models import shared_stress_study as study


def test_effective_float32_boundary_does_not_round_up():
    a = np.float32(.1)
    b = np.nextafter(a, np.float32(np.inf))
    threshold = (float(a)+float(b))*.5
    cut = p.effective_float32_cut(threshold)
    for value in (a,b,np.nextafter(a,np.float32(-np.inf))):
        assert (float(value)<=threshold)==(float(value)<=cut)


def test_cpp_prediction_matches_missing_indicators_and_float32_splits(tmp_path):
    try: p.compiler()
    except RuntimeError: pytest.skip('No native C++ compiler installed')
    rng = np.random.default_rng(12)
    X = rng.normal(size=(120,32)); X[::9,2]=np.nan
    y = (X[:,0] + X[:,1] > 0).astype(int)
    spec = dict(name='fixture',family='extra',params=dict(n_estimators=3,max_depth=3,min_samples_leaf=3))
    pipe = study.estimator(spec)
    with study.threadpool_limits(limits=2): pipe.fit(X,y)
    bundle = {'pipeline':pipe,'threshold':.47,'calibration':{'slope':1.1,'intercept':-.2}}
    report = p.run_parity(bundle,np.vstack([X,np.full((1,32),np.nan)]),tmp_path)
    assert report['class_mismatches']==0 and report['max_probability_error']<2e-12
    assert report['cutoff_boundary_checks']>0 and not report['production_header_written']
    assert report['host_only'] and not report['esp_measured']
