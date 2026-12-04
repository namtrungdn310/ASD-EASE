"""Compare isolated RR candidates on identical timelines; no flash or model changes."""
from pathlib import Path
import argparse
import csv
import hashlib
import io
import json
import math
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'backend/storage/local/hr-continuity-v1-20261203'
PROFILES=('before','clock_filter','median5','median3','median5_contact',
          'relaxed','median5_relaxed','fast_envelope','balanced','coherent','coherent5','cache_only')


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_once(text,old,new):
    if text.count(old)!=1:raise ValueError('Unexpected source snapshot: '+old[:70])
    return text.replace(old,new)


def snapshot():
    """Freeze current working files, never Git HEAD and never local credentials."""
    manifest=RUN/'baseline.json'
    if manifest.exists():
        raise FileExistsError('Baseline already exists; keep the original comparison immutable.')
    include=ROOT/'ai/edge_firmware/include'
    files=sorted((include/'processing').glob('*.h'))
    files += [include/'board_config.h',include/'MAX30102Sensor.h',
              ROOT/'ai/edge_firmware/src/main.cpp',
              ROOT/'ai/edge_firmware/src/sensors/MAX30102Sensor.cpp']
    hashes={}
    for source in files:
        target=RUN/'baseline'/source.relative_to(ROOT/'ai/edge_firmware')
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,target)
        hashes[str(source.relative_to(ROOT))]=sha(source)
    manifest.write_text(json.dumps({'files':hashes,'scope':'isolated RR replay; no credentials'},indent=2),encoding='utf-8')
    print('Frozen working-tree baseline; no production files changed.')


def verify():
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler:raise RuntimeError('Need g++/clang++ for native replay.')
    with TemporaryDirectory(prefix='asd-rr-characterization-') as directory:
        for profile,flags in (
            ('before',[]),('cache_only',['-DHR_CACHE_RETAIN']),
            ('clock_filter',['-DRR_CLOCK_FIXED','-DHR_CACHE_RETAIN'])):
            exe=Path(directory)/(profile+'.exe')
            subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',*flags,
                '-I',str(RUN/'candidates'/profile/'include'),
                str(ROOT/'ai/edge_firmware/tests/native/rr_continuity_characterization.cpp'),
                '-o',str(exe)],check=True)
            print(profile,flush=True)
            subprocess.run([str(exe)],check=True)


def stage():
    baseline=RUN/'baseline/include'
    if not baseline.is_dir():raise FileNotFoundError('Create the immutable baseline with snapshot first.')
    compiler=shutil.which('g++') or shutil.which('clang++')
    if not compiler:raise RuntimeError('Need g++/clang++ for native replay.')
    for profile in PROFILES:
        include=RUN/'candidates'/profile/'include'
        shutil.copytree(baseline,include,dirs_exist_ok=True)
        tracker=(include/'processing/ppg_beat_tracker.h').read_text(encoding='utf-8')
        stability=(include/'processing/hr_stability.h').read_text(encoding='utf-8')
        if profile not in ('before','cache_only'):
            tracker=replace_once(tracker,'''    // Giữ timestamp hợp lệ trong lúc cổ tay vẫn tiếp xúc để dashboard vẽ nét liền ổn định giữa 2 nhịp
    if (result_.valid && measuredAtMs - lastBeatMs_ <= 2500) {
      result_.measuredAtMs = measuredAtMs;
    }
''','''    // Mốc HR chỉ thay đổi khi một khoảng RR mới được chấp nhận.
    // Mẫu PPG/cache mới không gia hạn tuổi của cùng một nhịp.
''')
        if profile!='before':
            if profile!='cache_only':
                stability=replace_once(stability,'float motionLevel = 0.0f, float signalQuality = 1.0f)',
                                  'float motionLevel = 0.0f, float signalQuality = 1.0f, bool confirmedRr = false)')
            # Keep valid cached output within the ORIGINAL three-second lease.
            start=stability.index('    if (!rawValid')
            stop=stability.index('  bool isFreshStable')
            stability=stability[:start]+stability[start:stop].replace('freshStable_ = false;','freshStable_ = isFreshStable(nowMs);')+stability[stop:]
            if profile!='cache_only':
                stability=replace_once(stability,'const size_t reqLockCount = suspiciousRestartHarmonic ? 10U : 3U;',
                'const size_t reqLockCount = confirmedRr ? 1U : (suspiciousRestartHarmonic ? 10U : 3U);')
        if profile in ('relaxed','median5_relaxed','fast_envelope','balanced','coherent','coherent5'):
            stability=replace_once(stability,'const bool stepTooFast = (ratePerSec > 5.0f) || (stepDiff > 9.0f);',
                'const bool stepTooFast = !confirmedRr && ((ratePerSec > 5.0f) || (stepDiff > 9.0f));')
            stability=replace_once(stability,'rawMeasuredAtMs - harmonicSinceMs_ >= 12000 && harmonicRejectStreak_ >= 4 &&',
                'rawMeasuredAtMs - harmonicSinceMs_ >= (confirmedRr ? 2000U : 12000U) && harmonicRejectStreak_ >= 4 &&')
            stability=replace_once(stability,'rawMeasuredAtMs - shiftSinceMs_ >= 4000 &&',
                'rawMeasuredAtMs - shiftSinceMs_ >= (confirmedRr ? 1200U : 4000U) &&')
        if profile in ('coherent','coherent5'):
            stability=replace_once(stability,'harmonicRejectStreak_ >= 4 &&\n          candCount_ >= 4 && candidateSpan(4) <= 4.0f && stepDiff <= 2.5f',
                'harmonicRejectStreak_ >= 2 &&\n          candCount_ >= 2 && candidateSpan(2) <= std::max(6.0f, .08f*rawBpm) && stepDiff <= 6.0f')
            stability=replace_once(stability,'if (stepDiff <= 5.0f)', 'if (stepDiff <= std::max(6.0f, .08f*rawBpm))')
            stability=replace_once(stability,'if (shiftStreak_ >= 4 &&', 'if (shiftStreak_ >= (confirmedRr ? 2U : 4U) &&')
            stability=replace_once(stability,'candCount_ >= 4 && candidateSpan(4) <= 6.0f',
                'candCount_ >= 2 && candidateSpan(2) <= std::max(6.0f, .08f*rawBpm)')
            stability=replace_once(stability,'reanchorKalman(candidateMean(4), rawMeasuredAtMs);','reanchorKalman(candidateMean(2), rawMeasuredAtMs);')
        if profile in ('median5','median3','median5_contact','median5_relaxed','balanced','coherent5'):
            count=3 if profile=='median3' else 5
            tracker=replace_once(tracker,'static constexpr size_t kRateBufferSize = 8;',f'static constexpr size_t kRateBufferSize = {count};')
            old='''              } else {
                smoothedBpm_ = emaAlpha * medianBpm_ + (1.0f - emaAlpha) * smoothedBpm_;
              }'''
            tracker=replace_once(tracker,old,'''              } else {
                smoothedBpm_ = medianBpm_; // Kalman phía sau đã đảm nhiệm làm mượt theo RR.
              }''')
            tracker=replace_once(tracker,'              const float emaAlpha = (vpp < 65.0f) ? 0.22f : 0.30f;\n','')
        if profile in ('fast_envelope','balanced','coherent','coherent5'):tracker=tracker.replace('* 0.006f','* 0.02f')
        if profile=='median5_contact':
            path=include/'processing/ppg_contact.h';text=path.read_text(encoding='utf-8')
            text=replace_once(text,'present_ && settled_, restart','present_ && settled_ && !low_, restart')
            path.write_text(text,encoding='utf-8')
        (include/'processing/hr_stability.h').write_text(stability,encoding='utf-8')
        # Save uninstrumented candidate for an explicit later promotion.
        (include/'processing/ppg_beat_tracker.h').write_text(tracker,encoding='utf-8')
        audit=include.parent/'audit';shutil.copytree(include,audit,dirs_exist_ok=True)
        # Add provenance only at the TWO accepted-RR assignments, never cache refresh.
        n=0;parts=[]
        for line in tracker.splitlines(keepends=True):
            parts.append(line)
            if 'result_.measuredAtMs = measuredAtMs;' in line:
                n+=1
                if n<=2:parts.append('            result_.auditAcceptedAtMs = measuredAtMs;\n')
        tracker=''.join(parts)
        tracker=replace_once(tracker,'    bool valid = false;','    uint64_t auditAcceptedAtMs = 0;\n    bool valid = false;')
        assert n == (3 if profile in ('before','cache_only') else 2), 'Tracker assignment sites changed'
        (audit/'processing/ppg_beat_tracker.h').write_text(tracker,encoding='utf-8')
        exe=include.parent/'replay.exe'
        subprocess.run([compiler,'-std=c++17','-O2','-Wall','-Wextra','-Werror',
            *(['-DRR_CONTINUITY_CANDIDATE'] if profile not in ('before','cache_only') else []),
            '-I',str(audit),str(ROOT/'ai/edge_firmware/tests/native/rr_continuity_replay.cpp'),'-o',str(exe)],check=True)
    print('Staged',len(PROFILES),'candidates; production untouched.',flush=True)


def synthetic(bpm,*,kind='clean',seed=0,seconds=70,amplitude=150):
    rng=np.random.default_rng(seed);rows=[];expected=[];phase=0.;colored=0.
    for i in range(seconds*50):
        t=i/50
        target=bpm
        if kind=='step':target=bpm if t<25 else min(180,bpm+35)
        if kind=='ramp':target=min(200,bpm+min(40,max(0,t-15)))
        phase+=2*math.pi*target/3000
        pulse=amplitude*math.sin(phase)+.22*amplitude*math.sin(2*phase+.4)
        if kind=='weak':pulse*=.30
        noise=rng.normal(0,10 if kind in ('noisy','weak') else 1)
        if kind=='short_dip' and 30<=t<30.06:pulse=-9900
        if kind=='loss' and 30<=t<34:pulse=0
        if kind in ('flat','white','colored','motion_only'):
            colored=.94*colored+.06*rng.normal(0,150)
            pulse={'flat':0,'white':rng.normal(0,120),'colored':colored,
                   'motion_only':120*math.sin(2*math.pi*1.6*t)}[kind]
        ir=int(round(10000+pulse+noise));red=int(round(10000+.8*pulse+noise))
        rows.append((1000+20*i,red,ir));expected.append(target)
    return rows,np.asarray(expected)


def replay_data(profile,rows):
    text=''.join(','.join(map(str,row))+'\n' for row in rows)
    exe=RUN/'candidates'/profile/'replay.exe'
    output=subprocess.run([str(exe)],input=text,text=True,capture_output=True,check=True)
    return np.atleast_2d(np.loadtxt(io.StringIO(output.stdout),delimiter=','))


def replay(profile,rows,reference=None,negative=False):
    data=replay_data(profile,rows)
    t=data[:,0];published=data[:,1]>0
    truthful=published & (data[:,3]>0) & (t>=data[:,3]) & (t-data[:,3]<=3000)
    eligible=t>=t[0]+10000
    error=np.zeros(len(t));known=np.zeros(len(t),bool)
    if reference is not None:
        source_t=np.array(rows)[:,0]
        if callable(reference):ref=reference(t)
        else:ref=np.asarray(reference)[np.searchsorted(source_t,t)]
        known=np.isfinite(ref);error=np.abs(data[:,2]-ref)
    selected=truthful & eligible & known
    result={'seconds':int(np.sum(eligible)),'published_fraction':float(np.mean(published[eligible])),
        'fresh_evidence_fraction':float(np.mean(truthful[eligible])),
        'first_fresh_s':float((t[np.flatnonzero(truthful)[0]]-t[0])/1000) if truthful.any() else None,
        'mae':float(np.mean(error[selected])) if selected.any() else None,
        'correct_fraction':float(np.mean((truthful & (error<=5))[eligible & known])) if known.any() else None,
        'wrong_over10_fraction':float(np.mean((truthful & (error>10))[eligible & known])) if known.any() else None,
        'negative_published_fraction':float(np.mean(published[eligible])) if negative else None,
        'negative_fresh_fraction':float(np.mean(truthful[eligible])) if negative else None}
    if reference is not None:
        after=t>=t[0]+25000
        good=np.flatnonzero(after & truthful & (error<=5))
        result['after25_first_correct_s']=float((t[good[0]]-t[0]-25000)/1000) if len(good) else None
    return result


def load_case(phase,case):
    """Reconstruct a case from the frozen report, not an evolving file glob."""
    name,category=case['name'],case['category']
    if category=='synthetic':
        parts=name.rsplit('_',1)
        negative=not (len(parts)==2 and parts[-1].isdigit())
        kind,bpm=(name,80) if negative else (parts[0],int(parts[1]))
        rows,reference=synthetic(bpm,kind=kind,seed=20261203 if phase=='development' else 20261207,
            amplitude=150 if phase=='development' or negative else 110)
        return rows,None if negative else reference,negative,[]
    if category=='device_no_hr_reference':
        path=ROOT/'backend/storage/local'/name
        with path.open(encoding='utf-8-sig') as file:
            rows=[tuple(int(row[k]) for k in ('t_ms','red','ir')) for row in csv.DictReader(file)]
        return rows,None,False,[path]
    from benchmark_ppg_reference import prepare_signal
    matches=list((ROOT/'backend/storage/local').glob('**/'+name))
    if len(matches)!=1:raise ValueError('Expected exactly one reference source: '+name)
    path=matches[0];numeric=path.with_name(name.replace('_Signals','_Numerics'))
    payload,_=prepare_signal(path)
    rows=[tuple(map(int,row.split(','))) for row in payload.splitlines()]
    values=np.genfromtxt(numeric,delimiter=',',names=True,autostrip=True)
    def reference(times):
        return np.interp((times-1000)/1000,values[values.dtype.names[0]],values['HR'])
    return rows,reference,False,[path,numeric]


def freeze_inputs():
    target=RUN/'input_manifest.json'
    if target.exists():raise FileExistsError('Input manifest already frozen.')
    sources={};reports={}
    for phase in ('development','validation'):
        path=RUN/f'{phase}.json';reports[phase]=sha(path)
        for case in json.loads(path.read_text(encoding='utf-8'))['records']:
            for source in load_case(phase,case)[3]:sources[source.relative_to(ROOT).as_posix()]=sha(source)
    current=json.loads((RUN/'current-wrist.json').read_text(encoding='utf-8'))
    source=ROOT/'backend/storage/local'/current['source_file']
    assert sha(source)==current['source_sha256']
    sources[source.relative_to(ROOT).as_posix()]=sha(source)
    target.write_text(json.dumps({'reports':reports,'source_files':sources,
        'reference':'instantaneous ECG-monitor HR, interpolated at 1Hz output; missing values excluded',
        'warmup_seconds':10,'note':'Internal comparison, not independent wrist accuracy validation.'},indent=2),encoding='utf-8')
    print('Frozen',len(sources),'source files and original report hashes.')


def validate_inputs():
    manifest=json.loads((RUN/'input_manifest.json').read_text(encoding='utf-8'))
    for name,digest in manifest['source_files'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Input changed: '+name)
    for phase,digest in manifest['reports'].items():
        if sha(RUN/f'{phase}.json')!=digest:raise ValueError('Original report changed: '+phase)


def compare_cache():
    validate_inputs();records=[]
    for phase in ('development','validation'):
        report=json.loads((RUN/f'{phase}.json').read_text(encoding='utf-8'))
        for case in report['records']:
            rows,reference,negative,_=load_case(phase,case)
            profiles={p:replay(p,rows,reference,negative) for p in ('before','cache_only')}
            before,after=(replay_data(p,rows) for p in ('before','cache_only'))
            common=(before[:,1]>0)&(after[:,1]>0)
            records.append({'phase':phase,'name':case['name'],'category':case['category'],
                'profiles':profiles,
                'accepted_state_identical':bool(np.array_equal(before[:,[0,3,4,5,6,7,8,9,10]],after[:,[0,3,4,5,6,7,8,9,10]])),
                'common_published_bpm_identical':bool(np.array_equal(before[common,2],after[common,2]))})
    (RUN/'cache-evaluation.json').write_text(json.dumps({'records':records},indent=2,allow_nan=False),encoding='utf-8')
    worse=[r['phase']+'/'+r['name'] for r in records if
        r['profiles']['before']['negative_published_fraction'] is not None and
        r['profiles']['cache_only']['negative_published_fraction']>r['profiles']['before']['negative_published_fraction']]
    assert all(r['accepted_state_identical'] and r['common_published_bpm_identical'] for r in records)
    print('Compared',len(records),'cases; accepted histories identical. Negative-control regressions:',worse)


def compare_current():
    validate_inputs()
    source=json.loads((RUN/'current-wrist.json').read_text(encoding='utf-8'))
    path=ROOT/'backend/storage/local'/source['source_file']
    assert sha(path)==source['source_sha256']
    with path.open(encoding='utf-8-sig') as file:
        rows=[tuple(int(row[k]) for k in ('t_ms','red','ir')) for row in csv.DictReader(file)]
    result={'source_file':source['source_file'],'source_sha256':sha(path),
        'no_synchronous_hr_reference':True,
        'profiles':{p:replay(p,rows) for p in ('before','balanced','cache_only')}}
    (RUN/'current-wrist-recheck.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    for profile,metrics in result['profiles'].items():
        print(profile,'published',metrics['published_fraction'],'RR-fresh',metrics['fresh_evidence_fraction'])


def decision():
    validate_inputs()
    baseline=json.loads((RUN/'baseline.json').read_text(encoding='utf-8'))
    changed=[name for name,digest in baseline['files'].items() if sha(ROOT/name.replace('\\','/'))!=digest]
    assert not changed,'Production changed during experiment: '+str(changed)
    selection=json.loads((RUN/'selection.json').read_text(encoding='utf-8'))
    assert selection['development_sha256']==sha(RUN/'development.json')
    for name,digest in selection['selected_hashes'].items():
        assert sha(RUN/'candidates'/selection['selected_profile']/'include/processing'/name)==digest
    current=json.loads((RUN/'current-wrist.json').read_text(encoding='utf-8'))
    cache=json.loads((RUN/'cache-evaluation.json').read_text(encoding='utf-8'))
    regressions=[r['phase']+'/'+r['name'] for r in cache['records'] if
        r['profiles']['before']['negative_published_fraction'] is not None and
        r['profiles']['cache_only']['negative_published_fraction']>r['profiles']['before']['negative_published_fraction']]
    assert regressions, 'Review decision if the measured regression no longer exists.'
    assert current['profiles']['balanced']['published_fraction']<current['profiles']['before']['published_fraction']
    result={'decision':'DO_NOT_PROMOTE','firmware_flashed':False,'production_hashes_unchanged':True,
        'selected_profile':selection['selected_profile'],
        'reasons':['Paired wrist trace does not prove better continuity or acquisition latency.',
                   'Cache-only fix increases publication on a colored-noise negative control.'],
        'cache_negative_regressions':regressions,
        'limitations':['No synchronous wrist HR reference; no clinical accuracy claim.',
            'Periodic motion remains indistinguishable from a pulse in this IR-only replay.',
            'Per-PPG HR timestamp renewal remains in running firmware; not declared fixed.'],
        'evidence_sha256':{p:sha(RUN/p) for p in ('baseline.json','input_manifest.json','selection.json',
            'development.json','validation.json','current-wrist.json','current-wrist-recheck.json','cache-evaluation.json')}}
    (RUN/'decision.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('DO_NOT_PROMOTE; production hashes unchanged; no flash.')


def run(phase):
    if (RUN/f'{phase}.json').exists():
        raise FileExistsError('Keep the original comparison immutable; use a new RUN for a new experiment.')
    records=[];seed=20261203 if phase=='development' else 20261207
    def add(name,rows,reference=None,negative=False,category='synthetic'):
        r={'name':name,'category':category,'profiles':{}}
        for profile in PROFILES:r['profiles'][profile]=replay(profile,rows,reference,negative)
        records.append(r)
    bpms=(40,60,75,90,105,120,150,180,200) if phase=='development' else (45,65,85,110,135,160,190)
    for bpm in bpms:
        for kind in ('clean','weak','noisy','step','ramp','short_dip'):
            rows,ref=synthetic(bpm,kind=kind,seed=seed,amplitude=150 if phase=='development' else 110)
            add(f'{kind}_{bpm}',rows,ref)
    for kind in ('flat','white','colored','motion_only'):
        rows,_=synthetic(80,kind=kind,seed=seed);add(kind,rows,negative=True)
    # Keep raw sources as observational availability evidence, never BPM truth.
    traces=sorted(p for p in (ROOT/'backend/storage/local').glob('ppg-*.csv') if '-motion' not in p.name)
    for index,path in enumerate(traces):
        if index%2!=(0 if phase=='development' else 1):continue
        with path.open(encoding='utf-8-sig') as f:
            source=list(csv.DictReader(f))
        if not source or not {'t_ms','red','ir'}<=source[0].keys():continue
        rows=[tuple(int(r[k]) for k in ('t_ms','red','ir')) for r in source]
        if len(rows)<650 or any(b[0]<=a[0] for a,b in zip(rows,rows[1:])):continue
        add(path.name,rows,category='device_no_hr_reference')
    # Public files were already downloaded by earlier studies; never download here.
    files=sorted((ROOT/'backend/storage/local').glob('**/bidmc_*_Signals.csv'))
    if files:
        from benchmark_ppg_reference import prepare_signal
        for i,path in enumerate(files):
            if i%2!=(0 if phase=='development' else 1):continue
            numeric=path.with_name(path.name.replace('_Signals','_Numerics'))
            if not numeric.exists():continue
            text,_=prepare_signal(path);rows=[tuple(map(int,r.split(','))) for r in text.splitlines()]
            numbers=np.genfromtxt(numeric,delimiter=',',names=True,autostrip=True)
            def reference(times,n=numbers):
                seconds=(times-1000)/1000
                return np.interp(seconds,n[n.dtype.names[0]],n['HR'])
            add(path.name,rows,reference,category='public_finger_ecg_monitor_reference')
    report={'phase':phase,'baseline_hash':sha(RUN/'baseline.json'),'records':records,
        'notes':['Baseline displayed freshness and true-RR freshness reported separately.',
                 'Replay bypasses I2C/network. Motion input zero for all profiles; AGC disabled as in current build.',
                 'Synthetic positives have waveform reference; raw human traces do not have synchronous HR reference.'],
        'profile_hashes':{p:{name:sha(RUN/'candidates'/p/'include/processing'/name) for name in
            ('ppg_beat_tracker.h','hr_stability.h','ppg_contact.h')} for p in PROFILES}}
    (RUN/f'{phase}.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    for profile in PROFILES:
        known=[r['profiles'][profile] for r in records if r['category']=='synthetic' and r['profiles'][profile]['correct_fraction'] is not None]
        human=[r['profiles'][profile]['fresh_evidence_fraction'] for r in records if r['category']=='device_no_hr_reference']
        print(profile,'correct',round(np.mean([x['correct_fraction'] for x in known]),4),
            'mae',round(np.mean([x['mae'] for x in known if x['mae'] is not None]),3),
            'device fresh',round(np.mean(human),4) if human else None,flush=True)
    print('SAVED',phase,'records',len(records),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('phase',choices=('snapshot','stage','verify','freeze','compare-cache','current','decision','development','validation'))
    args=parser.parse_args()
    if args.phase=='snapshot':snapshot()
    elif args.phase=='stage':stage()
    elif args.phase=='verify':verify()
    elif args.phase=='freeze':freeze_inputs()
    elif args.phase=='compare-cache':compare_cache()
    elif args.phase=='current':compare_current()
    elif args.phase=='decision':decision()
    else:run(args.phase)
