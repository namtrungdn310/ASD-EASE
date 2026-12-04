"""Native production C++ vs independent Python feature formulas; no participant data."""
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest
from src.feature_extraction.edge_features import EdaMapper, FEATURE_NAMES, extract_features
from src.feature_extraction.edge_pipeline import build_replay, model_stages, probe_features, replay, COLUMNS


@pytest.fixture(scope='module')
def native(tmp_path_factory):
    folder=tmp_path_factory.mktemp('edge-feature-native')
    return build_replay(folder/'pipeline.exe'),build_replay(folder/'probe.exe',probe=True)


def feature_cases():
    rng=np.random.default_rng(303)
    cases=[]
    for n in [1,4,17,60]:
        ne=min(240,n*4);na=min(600,n*10)
        cases.append((np.full(ne,1.9574),np.tile([.1,-.3,10.02],(na,1)),np.full(n,80.0),75.0))
    for i in range(24):
        ne,na,nh=240,600,60
        eda=2+np.arange(ne)*.001+rng.normal(0,.03,ne)
        acc=rng.normal(0,.3,(na,3))+[.2,-1.3,9.5]
        hr=80+np.arange(nh)*.1+rng.normal(0,2,nh)
        hr[rng.random(nh)<.2]=np.nan
        if i%6==0:hr[:]=np.nan
        elif i%6==1:hr[:20]=np.nan
        elif i%6==2:hr[4:45]=np.nan
        elif i%6==3:hr[::3]=250
        elif i%6==4:hr[:]=[40,200,np.nan,0,np.nan]*12
        cases.append((eda,acc,hr,72.0))
    return cases


def test_all_36_features_match_actual_cpp_with_missing_hr_and_partial_buffers(native):
    _,probe=native
    cases=feature_cases()
    actual=probe_features(probe,cases)
    expected=np.array([list(extract_features(*case).values()) for case in cases])
    assert actual.shape==expected.shape==(28,36)
    np.testing.assert_allclose(actual,expected,atol=8e-4,rtol=8e-5)
    # Missingness remains explicit even when the old algorithm imputes a resting value.
    missing=actual[4]
    assert missing[27:30].tolist()==[0,0,0]
    assert missing[30]==72
    assert list(extract_features(*cases[0]))==list(FEATURE_NAMES)


def test_mapping_deadband_calibration_invalid_and_policy_context_matches_cpp(native):
    _,probe=native
    rng=np.random.default_rng(405)
    records=[];expected=[]; mapper=EdaMapper()
    for i in range(320):
        reset=i in (0,170)
        if reset:mapper=EdaMapper()
        adc=1800+int(rng.integers(-4,5)) if i<30 else int(1800+350*np.sin(i/35))
        status=2 if 10<=i<20 else 0 if 60<=i<70 else 1
        if i in (71,72):adc=0 if i==71 else 4095
        us=np.nan if i<170 else 3.0+.6*np.sin(i/40)
        attention=100<=i<125;impacts=3 if 140<=i<160 else 0
        latest_hr=100 if 80<=i<100 else np.nan if i<5 else 75
        records.append([adc,status,us,int(attention),impacts,latest_hr,75,int(reset)])
        expected.append(mapper.sample(adc,{0:'ERROR',1:'VALID',2:'CALIBRATING'}[status],None if np.isnan(us) else us,
                                      attention,impacts,None if np.isnan(latest_hr) else latest_hr,75))
    wire=''.join(','.join(str(x) for x in row)+'\n' for row in records)
    output=subprocess.run([str(probe),'--eda'],input=wire,text=True,capture_output=True,check=True)
    actual=np.array([float(x) for x in output.stdout.splitlines()])
    np.testing.assert_allclose(actual,expected,atol=4e-5,rtol=2e-5)
    assert np.all(actual[:10]==actual[0])  # The ±6 ADC deadband is not removed.


def driver_trace(seconds=90):
    rows=[]
    for t in range(50,seconds*1000+1,50):
        hr=80 if t<75000 else 103
        adc=1800 if t<75000 else 2300
        rows.append([t,1,1,hr,t,0,0,9.80665,0,0,0,adc,1,0,1,750,1000,0,0,0,np.nan,1,1])
    return np.asarray(rows,dtype=float)


def test_full_driver_to_features_logit_hybrid_and_policy(native):
    engine,_=native
    output=replay(engine,driver_trace(105))
    inferences=[];previous=0
    for row in output:
        if row['inference_id']>previous:
            inferences.append(row);previous=row['inference_id']
    assert inferences and inferences[0]['timestamp_ms']>=60000
    assert all(b['timestamp_ms']-a['timestamp_ms']==10000 for a,b in zip(inferences,inferences[1:]))
    assert inferences[0]['state']=='NORMAL'
    assert any(r['state']=='ATTENTION' for r in inferences)
    for result in inferences:
        assert result['available']
        expected=model_stages(result['features'])
        for key in ('logit','raw_probability','calibrated_probability'):
            assert result[key]==pytest.approx(expected[key],abs=2e-4),key
        assert 0.01<=result['probability']<=.99
        assert result['reason_code'] in {'QUIET_HAND_GUARD','MULTISENSOR_EVIDENCE','PARTIAL_EVIDENCE','REPEATED_IMPACT'}


def test_contact_pause_reacquisition_reset_and_no_wear_never_claim_prediction(native):
    engine,_=native
    trace=driver_trace(155)
    trace[(trace[:,0]>=70000)&(trace[:,0]<78000),1:3]=0
    trace[trace[:,0]==145000,13]=1
    output=replay(engine,trace)
    rows={r['timestamp_ms']:r for r in output}
    assert rows[76000]['state']=='UNCERTAIN' and not rows[76000]['available']
    assert rows[80000]['state']=='CALIBRATING'
    assert rows[140000]['available']
    assert rows[146000]['state']=='CALIBRATING'
    assert rows[146000]['inference_id']>=rows[140000]['inference_id']
    table=driver_trace(65);table[:,1:3]=0;table[:,3]=np.nan;table[:,22]=0
    assert all(not row['available'] and row['state']=='UNCERTAIN' for row in replay(engine,table))


@pytest.mark.parametrize('column,value',[(0,1.5),(11,4096),(12,3),(17,256),(4,10**10),(1,2)])
def test_replay_rejects_ambiguous_or_dangerous_driver_values(native,column,value):
    engine,_=native
    rows=driver_trace(1);rows[0,column]=value
    with pytest.raises(ValueError):replay(engine,rows)


def test_reference_rejects_missing_or_unsanitized_non_hr_buffers():
    with pytest.raises(ValueError):extract_features([],[[0,0,9.8]],[80])
    with pytest.raises(ValueError):extract_features([2],[[0,np.nan,9.8]],[80])


def test_exact_motion_threshold_uses_cpp_float_precision(native):
    _,probe=native
    cases=[]
    for n in (60,600):
        for offset in (-1e-5,0,1e-5):
            acc=np.tile([[0,0,9.80665-.5+offset],[0,0,9.80665+.5]],(n//2,1))
            cases.append((np.full(240,1.9574),acc,np.full(60,80),75))
    actual=probe_features(probe,cases)[:,20]
    expected=[extract_features(*case)['acc_motion_intensity'] for case in cases]
    np.testing.assert_allclose(actual,expected,atol=1e-7,rtol=0)


def test_scr_threshold_and_plateau_decisions_use_cpp_float_precision(native):
    _,probe=native
    cases=[]
    for amplitude in (.009,.01,.010526,.01052632,.0105265,.02):
        for width in (1,3,5):
            eda=np.full(240,1.9574,dtype=np.float32)
            eda[40:40+width]+=amplitude;eda[100:100+width]+=amplitude
            cases.append((eda,np.tile([0,0,9.81],(600,1)),np.full(60,80),75))
    actual=probe_features(probe,cases)
    expected=np.array([list(extract_features(*case).values()) for case in cases])
    np.testing.assert_array_equal(actual[:,12],expected[:,12])
    np.testing.assert_allclose(actual,expected,atol=8e-4,rtol=8e-5)


def test_contract_names_model_order_and_versions_are_locked():
    root=Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:sys.path.insert(0,str(root))
    from scripts.check_feature_pipeline import validate_contract
    contract,hashes=validate_contract()
    assert contract['window']['eda_slots']==240
    assert contract['window']['acc_slots']==600
    assert contract['window']['hr_slots']==60
    assert contract['window']['step_hr_slots']==10
    assert not contract['eda']['physical_unit_claim']
    assert len(hashes)==2


def test_equal_column_names_are_insufficient_to_merge_training_sources():
    from src.feature_extraction.feature_contract import require_training_compatibility,training_compatibility
    valid={'source':'fixtureA','feature_version':'test-v1','feature_contract_sha256':'a'*64,
           'preprocessing_version':'test-map-v1','input_evidence':'verified_for_declared_projection'}
    assert require_training_compatibility([valid,{**valid,'source':'fixtureB'}])['compatible']
    with pytest.raises(ValueError):require_training_compatibility([valid,{**valid,'feature_version':'legacy'}])
    with pytest.raises(ValueError):require_training_compatibility([valid,{**valid,'input_evidence':'1Hz-not-verified'}])
    assert not training_compatibility([])['compatible']
