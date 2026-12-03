"""C++ completed-bin extractor and active model against independent Python."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest
from src.feature_extraction import shared_projection as p

ROOT=Path(__file__).resolve().parents[2]

@pytest.fixture(scope='module')
def probe(tmp_path_factory):
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler:pytest.fail('Native C++ compiler required for integration parity')
    exe=tmp_path_factory.mktemp('shared-runtime')/'probe.exe'
    subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',
        '-I',str(ROOT/'ai/edge_firmware/include'),
        str(ROOT/'ai/edge_firmware/tests/native/shared_feature_probe.cpp'),'-o',str(exe)],check=True)
    return exe

def test_packaged_header_has_locked_provenance():
    path=ROOT/'ai/edge_firmware/include/model_generated_shared_v1.h'
    meta=json.loads(path.with_suffix('.json').read_text())
    assert hashlib.sha256(path.read_bytes()).hexdigest()==meta['header_sha256']
    assert meta['model_sha256']=='41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90'
    assert (meta['input_features'],meta['internal_inputs'],meta['threshold'])==(32,39,.44)

def test_native_projection_matches_python_with_gaps_medians_and_reset(probe):
    rng=np.random.default_rng(725)
    commands=[];expected=[]
    for case in range(12):
        commands.append('reset 0');times=[];values=[]
        for second in range(125):
            if case%3==0 and 42<=second<78:continue
            for offset in (17,419):
                row=np.r_[1800+rng.normal(0,40),rng.normal(0,.1,3)+[.2,-.3,9.8],80+rng.normal(0,4)]
                row[rng.random(5)<.12]=np.nan
                t=second*1000+offset;times.append(t);values.append(row)
                commands.append('add '+str(t)+' '+' '.join(str(v) for v in row))
        commands+=['flush 125000','probe 125000']
        x=np.array(values);channels={name:p.bin_channel(times,x[:,i],**({'minimum':0,'maximum':4095} if i==0 else {})) for i,name in enumerate(p.CHANNELS)}
        rows=p.relative_gsr(p.combine_channels(channels));window=[r for r in rows if 65000<r['end_ms']<=125000]
        expected.append(list(p.extract(window,65000,125000).values()))
    output=subprocess.run([str(probe)],input='\n'.join(commands)+'\n',text=True,capture_output=True,check=True)
    actual=np.array([[float(v) for v in line.split()] for line in output.stdout.splitlines()])
    reference=np.array([[np.nan if v is None else v for v in row] for row in expected])
    np.testing.assert_allclose(actual[:,:32],reference,rtol=1e-11,atol=1e-11,equal_nan=True)
    # Active-model arithmetic is checked in CI without personal training data.
    # The historical forest has separate provenance/rollback checks.
    from scipy.special import expit
    meta=json.loads((ROOT/'ai/edge_firmware/include/model_generated_shared_active.json').read_text())
    linear=meta['linear'];missing=~np.isfinite(reference)
    filled=np.where(missing,np.array(meta['medians']),reference)
    inputs=np.column_stack((filled,missing[:,meta['indicators']]))
    probability=expit(((inputs-np.array(linear['means']))/np.array(linear['scales']))@
        np.array(linear['coefficients'])+linear['intercept'])
    np.testing.assert_allclose(actual[:,32],probability,rtol=0,atol=1e-12)
    threshold=meta['class_threshold']
    assert np.array_equal(actual[:,32]>=threshold,probability>=threshold)
    model=ROOT/'ai/models/shared-model-selection-v2/final/model.joblib'
    if model.exists():
        import joblib
        assert hashlib.sha256(model.read_bytes()).hexdigest()==meta['model_sha256']
        bundle=joblib.load(model)
        probability=bundle['pipeline'].predict_proba(reference)[:,1]
        np.testing.assert_allclose(actual[:,32],probability,rtol=0,atol=1e-12)
        assert np.array_equal(actual[:,32]>=threshold,probability>=threshold)
