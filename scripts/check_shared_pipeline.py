"""Replay existing device snapshots through C++ features+forest, without training."""
from pathlib import Path
from collections import defaultdict
import hashlib
import json
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai'))
from src.feature_extraction import shared_projection as p

def main():
    source=ROOT/'raw_captures.jsonl'
    groups=defaultdict(list)
    for index,line in enumerate(source.read_text(encoding='utf-8').splitlines()):
        batch=json.loads(line)
        key=(batch['subject_id'],batch['device_id'],batch['session_id'] or str(index))
        groups[key].extend(batch['samples'])
    commands=[];expected=[]
    for samples in groups.values():
        commands.append('reset 0');samples.sort(key=lambda s:s['timestamp_ms'])
        times=[s['timestamp_ms'] for s in samples]
        fields=('gsr_raw','ax','ay','az','hr_bpm')
        columns=np.array([[np.nan if s.get(k) is None else s[k] for k in fields] for s in samples],dtype=float)
        channels={name:p.bin_channel(times,columns[:,i],**({'minimum':0,'maximum':4095} if i==0 else {})) for i,name in enumerate(p.CHANNELS)}
        rows=p.relative_gsr(p.combine_channels(channels));last_probe=-1
        for t,values in zip(times,columns):
            commands.append('add '+str(t)+' '+' '.join(map(str,values)))
            end=t//1000*1000
            if end<rows[0]['end_ms']+59000 or end-last_probe<10000:continue
            commands.extend(['flush '+str(end),'probe '+str(end)]);last_probe=end
            window=[row for row in rows if end-60000<row['end_ms']<=end]
            expected.append(list(p.extract(window,end-60000,end).values()))
    with TemporaryDirectory(prefix='asd-shared-replay-') as directory:
        exe=Path(directory)/'probe.exe';compiler=shutil.which('g++') or shutil.which('clang++')
        if not compiler:raise RuntimeError('C++ compiler required')
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror','-I',str(ROOT/'ai/edge_firmware/include'),
            str(ROOT/'ai/edge_firmware/tests/native/shared_feature_probe.cpp'),'-o',str(exe)],check=True)
        result=subprocess.run([str(exe)],input='\n'.join(commands)+'\n',text=True,capture_output=True,check=True)
    actual=np.array([[float(v) for v in line.split()] for line in result.stdout.splitlines()])
    reference=np.array([[np.nan if v is None else v for v in row] for row in expected])
    np.testing.assert_allclose(actual[:,:32],reference,atol=1e-10,rtol=1e-10,equal_nan=True)
    import joblib
    manifest=json.loads((ROOT/'ai/edge_firmware/include/model_generated_shared_active.json').read_text())
    model=ROOT/'ai/models/shared-model-selection-v2/final/model.joblib'
    if hashlib.sha256(model.read_bytes()).hexdigest()!=manifest['model_sha256']:raise ValueError('Artifact changed')
    probability=joblib.load(model)['pipeline'].predict_proba(reference)[:,1]
    np.testing.assert_allclose(actual[:,32],probability,rtol=0,atol=1e-12)
    threshold=manifest['class_threshold']
    mismatch=int(np.count_nonzero((actual[:,32]>=threshold)!=(probability>=threshold)))
    if mismatch:raise ValueError('Decision mismatch')
    report={'model_version':manifest['model_version'],'class_threshold':threshold,
        'snapshot_groups':len(groups),'windows':len(reference),'class_mismatches':mismatch,
        'feature_max_absolute_error':float(np.nanmax(np.abs(actual[:,:32]-reference))),
        'probability_max_absolute_error':float(np.max(np.abs(actual[:,32]-probability))),
        'claim':'Numerical pipeline parity on existing data, not new participant accuracy'}
    output=ROOT/'backend/storage/local/shared-runtime-replay.json';output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report))

if __name__=='__main__':main()
