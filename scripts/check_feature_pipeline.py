"""Check native/Python feature parity and audit source compatibility without training.

Real 1Hz snapshot windows are used only as mathematical buffer probes. They do not
reconstruct lost EDA4Hz/ACC10Hz, contact flags, RR or the old device's policy state.
"""
from __future__ import annotations
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai'))
sys.path.insert(0,str(ROOT))
from src.feature_extraction.edge_features import FEATURE_NAMES, FEATURE_VERSION, extract_features
from src.feature_extraction.edge_pipeline import build_replay, probe_features, source_fingerprint
from src.feature_extraction.feature_contract import training_compatibility
from scripts import rebuild_device_dataset as rebuild
from scripts.apply_dataset_annotations import verify as verify_annotations


def validate_contract():
    contract=json.loads((ROOT/'ai/contracts/edge_features_v1.json').read_text(encoding='utf-8'))
    if contract['feature_version']!=FEATURE_VERSION or tuple(f['name'] for f in contract['features'])!=FEATURE_NAMES:
        raise ValueError('Feature names/order differ from the reviewed contract')
    paths={'wesad':ROOT/'ai/models/production/wesad_logistic_regression_v1.json',
           'device':ROOT/'ai/models/device/real-p01-v1/report.json'}
    wesad=json.loads(paths['wesad'].read_text(encoding='utf-8'))
    device=json.loads(paths['device'].read_text(encoding='utf-8'))['candidate_artifact_noorient32_c005']
    if tuple(wesad['folded_weights'])!=FEATURE_NAMES or tuple(device['folded_weights'])!=FEATURE_NAMES:
        raise ValueError('Active model artifact feature order differs')
    return contract,{key:hashlib.sha256(path.read_bytes()).hexdigest() for key,path in paths.items()}


def synthetic_cases():
    rng=np.random.default_rng(303)
    cases=[]
    for i in range(32):
        n=60 if i>=4 else (1,4,17,60)[i]
        eda=2+np.arange(n*4)*.001+rng.normal(0,.03,n*4)
        acc=rng.normal(0,.3,(n*10,3))+[.2,-1.3,9.5]
        hr=80+np.arange(n)*.1+rng.normal(0,2,n)
        hr[rng.random(n)<.2]=np.nan
        if i%8==0:hr[:]=np.nan
        elif i%8==1:hr[:min(20,n)]=np.nan
        elif i%8==2:hr[4:45]=np.nan
        cases.append((eda,acc,hr,72.0))
    return cases


def probe_report(probe, cases):
    actual=probe_features(probe,cases)
    expected=np.array([list(extract_features(*case).values()) for case in cases])
    errors=np.abs(actual-expected)
    # Float input + ESP single-precision sums vs the independent double oracle.
    limits=8e-4+8e-5*np.abs(expected)
    failed=np.argwhere(errors>limits)
    return {'cases':len(cases),'features':36,'passed':len(failed)==0,
            'absolute_tolerance':8e-4,'relative_tolerance':8e-5,
            'max_absolute_error_by_feature':dict(zip(FEATURE_NAMES,errors.max(axis=0).tolist(),strict=True)),
            'mismatches':[{'case':int(i),'feature':FEATURE_NAMES[j],'cpp':float(actual[i,j]),
                           'python':float(expected[i,j])} for i,j in failed[:20]]}


def audit_device(source, probe):
    folder=source.resolve()
    notes=verify_annotations(folder)
    extractor=rebuild.load_extractor(ROOT/rebuild.EXTRACTOR)
    raw=(folder/'raw_captures.jsonl').read_bytes()
    batches=rebuild.read_batches(raw)
    cases=[];legacy=[]; counts=Counter();cohort_counts={}
    for _,batch in batches:
        samples=batch['samples']
        eda=extractor._adc_series_to_eda_us(extractor._extract_raw_adc_series(samples))
        cohort='field' if batch['subject_id'] in notes['cohorts']['field'] else 'legacy'
        cohort_counts.setdefault(cohort,Counter())
        cohort_counts[cohort]['batches']+=1;cohort_counts[cohort]['snapshots']+=len(samples)
        cohort_counts[cohort]['stress_snapshots' if batch['label'] else 'nonstress_snapshots']+=len(samples)
        for lo,hi in rebuild.slices(len(samples)):
            win=samples[lo:hi]; segment=eda[lo:hi]
            acc=[];last=[0,0,9.80665]
            for s in win:
                xyz=[s[k] for k in ('ax','ay','az')]
                if all(v is not None and np.isfinite(v) for v in xyz):last=xyz
                acc.append(last)
            hr=[np.nan if s['hr_bpm'] is None else s['hr_bpm'] for s in win]
            cases.append((segment,np.asarray(acc),hr,75.0))
            legacy.append(list(extractor.extract_window_features(win,precomputed_eda=segment).values()))
            counts['windows']+=1;cohort_counts[cohort]['windows']+=1
            counts['short_windows']+=hi-lo<60
            span=win[-1]['timestamp_ms']-win[0]['timestamp_ms']
            counts['full_window_over_65s']+=hi-lo==60 and span>65000
    result=probe_report(probe,cases)
    native=probe_features(probe,cases)
    old=np.asarray(legacy)
    difference=np.abs(native-old)
    return {
        'annotation_source_sha256':notes['source_sha256'],
        'annotated_source_sha256':notes['annotated_sha256'],
        'legacy_extractor_version':extractor.FEATURE_VERSION,
        'legacy_extractor_sha256':hashlib.sha256((ROOT/rebuild.EXTRACTOR).read_bytes()).hexdigest(),
        'cohorts':{k:dict(v) for k,v in cohort_counts.items()},'windows':dict(counts),
        'formula_parity_on_available_values':result,
        'probe_kind':'1hz_values_loaded_as_nominal_rate_buffers_for_formula_check_only',
        'exact_production_replay_available':False,
        'legacy_feature_formula_changed_columns':[name for name,delta in zip(FEATURE_NAMES,difference.max(axis=0)) if delta>8e-4],
        'legacy_max_absolute_difference':dict(zip(FEATURE_NAMES,difference.max(axis=0).tolist(),strict=True)),
        'missing_evidence':['4Hz EDA history','10Hz ACC history','HR acquisition timestamps','contact/settling flags',
                            'RR/PPG amplitude','historical baseline and impact/policy state'],
    }


def audit_wesad(path):
    rows=[]
    with path.open(encoding='utf-8-sig',newline='') as handle:
        reader=csv.DictReader(handle)
        missing=set(FEATURE_NAMES)-set(reader.fieldnames or [])
        if missing:raise ValueError(f'WESAD feature columns missing: {sorted(missing)}')
        for row in reader:rows.append(row)
    anchors={'acc_norm_mean':9.7492342,'acc_x_mean':2.5510299,'acc_y_mean':-.7888136,'acc_z_mean':1.5876733}
    return {'csv_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'rows':len(rows),
            'subjects':len({r['subject_id'] for r in rows}),
            'feature_names_match':True,'feature_semantics_match_production':False,
            'rows_different_from_production_anchor':{name:sum(abs(float(r[name])-anchor)>1e-4 for r in rows)
                                                       for name,anchor in anchors.items()},
            'differences':['physical EDA in microsiemens versus relative edge EDA index',
                           'ACC32Hz and raw gravity/orientation means versus edge10Hz anchored means',
                           'zero-padded centered tonic versus edge-clamped 20-slot tonic',
                           'unweighted HR/10-slot fill versus edge weighted HR/15-slot fill',
                           'legacy subject resting-HR median is computed from all labeled baseline samples, potentially beyond the current window'],
            'legacy_hr_fallback_may_use_future_baseline':True,
            'raw_and_normalized_sources_preserved':True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-bundle',type=Path)
    parser.add_argument('--wesad-csv',type=Path)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    contract,models=validate_contract()
    with tempfile.TemporaryDirectory(prefix='asd-feature-parity-') as directory:
        probe=build_replay(Path(directory)/('probe.exe' if os.name=='nt' else 'probe'),probe=True)
        result={'format':'asd-feature-parity-audit-v1','feature_version':FEATURE_VERSION,
                'source_hashes':source_fingerprint(),'model_hashes':models,
                'feature_contract_sha256':hashlib.sha256((ROOT/'ai/contracts/edge_features_v1.json').read_bytes()).hexdigest(),
                'synthetic_formula_parity':probe_report(probe,synthetic_cases()),
                'production_algorithm_mutations_performed_by_audit':False,'trained':False,'firmware_flashed':False,
                'merge_training_ready':False,
                'next_requirement':'Choose and validate a source-compatible training projection before fitting/scaling; retain explicit approximations.'}
        if args.device_bundle:result['device']=audit_device(args.device_bundle,probe)
        if args.wesad_csv:result['wesad']=audit_wesad(args.wesad_csv)
        inputs=[]
        if args.device_bundle:
            inputs.append({'source':'REAL+THCS snapshot exports','feature_version':'capture-snapshot-legacy-v1',
                           'preprocessing_version':'capture-snapshot-legacy-v1','input_evidence':'projection_not_verified_for_production'})
        if args.wesad_csv:
            inputs.append({'source':'WESAD features-v1','feature_version':'wesad-features-v1',
                           'preprocessing_version':'wesad-normalized-v1','input_evidence':'legacy_dataset_projection'})
        result['shared_training_compatibility']=training_compatibility(inputs)
        result['merge_training_ready']=result['shared_training_compatibility']['compatible']
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    passed=result['synthetic_formula_parity']['passed'] and result.get('device',{}).get('formula_parity_on_available_values',{}).get('passed',True)
    print(f'Formula parity: {"PASS" if passed else "FAIL"}; report: {args.report}')
    print('No training/flash. Snapshot numerical probes are NOT full multirate production replay.')
    return 0 if passed else 1

if __name__=='__main__':raise SystemExit(main())
