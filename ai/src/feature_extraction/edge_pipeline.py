"""Python adapter for the actual C++ pipeline: no second approximated implementation.

Input is driver output BEFORE EdgeAiInference, not 1 Hz dashboard snapshots.
RED/IR -> beat tracker/Kalman is upstream and is tested by the native HR suite.
"""
from pathlib import Path
import os
import shutil
import subprocess
import numpy as np
import hashlib
import json
import math
from .edge_features import FEATURE_NAMES

FEATURE_VERSION='edge-features-v1'
POLICY_VERSION='edge-policy-v1'
ROOT=Path(__file__).resolve().parents[3]
COLUMNS=['timestamp_ms','contact','settled','hr_bpm','hr_timestamp_ms','ax','ay','az',
         'gx','gy','gz','gsr_raw','gsr_status','reset','imu_status','rr_ms','ppg_amplitude','impacts_30s','suppress_impact',
         'exposure_settling','conductance_us','gyro_calibrated','has_hr_timestamp']

def build_replay(output, *, probe=False):
    compiler=shutil.which(os.environ.get('CXX','g++')) or shutil.which('clang++')
    if not compiler and Path('C:/msys64/ucrt64/bin/g++.exe').is_file(): compiler='C:/msys64/ucrt64/bin/g++.exe'
    if not compiler: raise RuntimeError('Install g++/clang++ or set CXX; native replay cannot be replaced by 1 Hz interpolation.')
    fw=ROOT/'ai/edge_firmware'
    subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror','-I',str(fw/'tests/native/stubs'),
                    '-I',str(fw/'include'),str(fw/'tests/native'/('edge_feature_probe.cpp' if probe else 'pipeline_replay.cpp')),
                    '-o',str(output)],check=True)
    return Path(output)

def replay(executable, rows):
    rows=np.asarray(rows,dtype=float)
    if rows.ndim!=2 or rows.shape[1]!=len(COLUMNS) or not len(rows): raise ValueError('Expected the 23 documented driver fields')
    if not np.isfinite(rows[:,0]).all() or np.any(np.diff(rows[:,0])<=0): raise ValueError('Monotonic timestamps required')
    integer_ranges={0:(0,2**53-1),1:(0,1),2:(0,1),4:(0,2**53-1),11:(0,4095),12:(0,2),13:(0,1),
                    14:(0,2),15:(0,2**32-1),17:(0,255),18:(0,1),19:(0,1),21:(0,1),22:(0,1)}
    for column,(low,high) in integer_ranges.items():
        v=rows[:,column]
        if not (np.isfinite(v).all() and np.all(v==np.floor(v)) and np.all((v>=low)&(v<=high))):
            raise ValueError(f'Invalid {COLUMNS[column]}')
    if np.isinf(rows).any() or np.any(rows[:,4]>rows[:,0]): raise ValueError('Invalid clock or infinite input')
    wire=''.join(','.join('nan' if np.isnan(v) else format(v,'.17g') for v in row)+'\n' for row in rows)
    result=subprocess.run([str(executable)],input=wire,text=True,capture_output=True,check=True,timeout=120)
    output=[]
    for line in result.stdout.splitlines():
        values=line.split(',')
        if len(values)!=46: raise ValueError('Unexpected native replay output format')
        output.append({'timestamp_ms':int(values[0]),'inference_id':int(values[1]),'state':values[2],
                       'available':values[3]=='1','probability':float(values[4]),'logit':float(values[5]),
                       'raw_probability':float(values[6]),'calibrated_probability':float(values[7]),
                       'reason_code':values[8],'native_host_us':float(values[9]),
                       'features':np.array(values[10:],dtype=float)})
    return output


def probe_features(executable, cases):
    lines=[]
    for eda, acc, hr, resting in cases:
        row=[len(eda),len(acc),len(hr),resting,*eda,*np.asarray(acc).ravel(),*hr]
        lines.append(','.join(format(float(v),'.17g') for v in row))
    result=subprocess.run([str(executable)],input='\n'.join(lines)+'\n',text=True,capture_output=True,check=True,timeout=120)
    return np.asarray([[float(v) for v in line.split(',')] for line in result.stdout.splitlines()])


def model_stages(features):
    """Independent JSON artifact calculation, before the existing physiological rules."""
    wesad=json.loads((ROOT/'ai/models/production/wesad_logistic_regression_v1.json').read_text(encoding='utf-8'))
    report=json.loads((ROOT/'ai/models/device/real-p01-v1/report.json').read_text(encoding='utf-8'))
    device=report['candidate_artifact_noorient32_c005']; blend=report['hybrid_artifact_active_30_70']
    x=dict(zip(FEATURE_NAMES,features,strict=True))
    z=wesad['folded_bias']+sum(wesad['folded_weights'][name]*x[name] for name in FEATURE_NAMES)
    zd=device['folded_bias']+sum(device['folded_weights'][name]*x[name] for name in FEATURE_NAMES)
    clip=lambda v:max(-blend['branch_logit_clamp'],min(blend['branch_logit_clamp'],v))
    platt=clip(blend['platt_a']*z+blend['platt_b'])
    zh=platt if x['eda_mean']>4.5 or x['eda_phasic_mean']>.60 else blend['wesad_weight']*platt+(1-blend['wesad_weight'])*clip(zd)
    probability=lambda v:1/(1+math.exp(-max(-16,min(16,v))))
    return {'logit':z,'raw_probability':min(.99,max(.01,probability(z))),'calibrated_probability':probability(zh)}


def source_fingerprint():
    fw=ROOT/'ai/edge_firmware'
    files=[fw/'include/processing/edge_ai_inference.h',fw/'include/model_generated.h',
           fw/'include/model_generated_real_p01_v1.h',fw/'include/model_config.h',Path(__file__),
           Path(__file__).with_name('edge_features.py'),fw/'tests/native/pipeline_replay.cpp',
           fw/'tests/native/edge_feature_probe.cpp',ROOT/'ai/contracts/edge_features_v1.json']
    return {str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
