"""Paired nested GroupCV of HR continuation. No deployment side effects."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import sklearn

from src.feature_extraction import hr_continuation as hr
from src.feature_extraction import shared_projection as projection
from src.models import family_selection_v2 as paired, final_refit, shared_stress_study as study
from src.models.stable_threshold import select_threshold

ROOT = study.ROOT
REPO = ROOT.parent
CONTRACT = ROOT/'contracts/hr_continuation_study_v1.json'
RUN = ROOT/'models/shared-stress-study-hr-continuation-v2'
SOURCE = ROOT/'data/processed/shared-stress/shared-stress-1hz-v1'


def config(): return json.loads(CONTRACT.read_bytes())
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path, obj): paired.write(path, obj)
def protected():
    paths = [ROOT/'edge_firmware/include'/name for name in (
        'model_generated_shared_v2.h', 'model_generated_shared_active.json',
        'shared_model_active.h', 'processing/shared_features.h', 'processing/shared_edge_ai.h')]
    paths += [SOURCE/name for name in ('manifest.json','observations.jsonl','segments.jsonl','windows.jsonl','dataset.csv')]
    return {str(p.relative_to(ROOT)): sha(p) for p in paths}


def begin():
    X, y, rows = final_refit.load_all()
    groups = study.group_ids(rows)
    cfg = config()
    plan = {'format':cfg['format'], 'config':cfg, 'config_sha256':sha(CONTRACT),
            'rows':len(y), 'subjects':len({r['subject_group'] for r in rows}),
            'components':len(set(groups)), 'protected_before':protected(),
            'recipe_sha256':{str(p.relative_to(ROOT)):sha(p) for p in (Path(__file__), Path(hr.__file__))},
            'dependencies_sha256':{str(p.relative_to(ROOT)):sha(p) for p in (
                Path(paired.__file__),Path(final_refit.__file__),Path(study.__file__),Path(projection.__file__),
                ROOT/'src/models/stable_threshold.py',ROOT/'src/feature_extraction/grouped_split.py')},
            'versions':{'numpy':np.__version__,'sklearn':sklearn.__version__},
            'historical_data_exposed':True,'independent_test_claim':False,
            'hr_true_beat_provenance_available_for_device_history':False,
            'production_changed':False}
    path = RUN/'plan.json'
    if path.exists() and json.loads(path.read_bytes()) != plan:
        raise ValueError('Inputs/recipe changed: retain evidence and create a new version')
    write(path,plan)
    for seed in cfg['outer_seeds']:
        paired.group_folds(X,y,rows,groups,cfg['outer_folds'],seed)
    return X,y,rows,groups


def key(row): return tuple(row.get(k) for k in ('source','subject_id','recording_id','segment_id'))


def segment_inputs(segment, recording):
    """Reproduce source preparation, including WESAD HR support at transitions."""
    selected=[]
    for row in recording:
        if not segment['start_ms']<row['end_ms']<=segment['end_ms']:continue
        if row['source']=='DEVICE' and row['segment_id']!=segment['segment_id']:continue
        value=dict(row,segment_id=segment['segment_id'])
        if row['source']=='WESAD' and row['end_ms']-10000<segment['original_interval'][0]:
            value['hr']=None
        selected.append(value)
    return sorted(selected,key=lambda r:r['end_ms'])


def prepare():
    X,y,windows,groups=begin();cfg=config()
    by_recording=defaultdict(list)
    with (SOURCE/'observations.jsonl').open(encoding='utf-8') as f:
        for line in f:
            row=json.loads(line)
            by_recording[key(row)[:3]].append(row)
    with (SOURCE/'segments.jsonl').open(encoding='utf-8') as f:
        segments=[json.loads(line) for line in f]
    matrices={};audit={}
    for scenario,gap in cfg['scenarios'].items():
        data={variant:[] for variant in hr.VARIANTS};masked=observed=0
        by_segment={variant:defaultdict(list) for variant in hr.VARIANTS}
        for segment in segments:
            recording=key(segment)[:3]
            original=segment_inputs(segment,by_recording[recording])
            phase=int(hashlib.sha256((str(recording)+str(cfg['gap_seed'])).encode()).hexdigest()[:8],16)%cfg['gap_period_seconds']
            inputs=[]
            for row in original:
                hide=gap>0 and (row['end_ms']//1000+phase)%cfg['gap_period_seconds']<gap
                observed+=row['hr'] is not None
                masked+=hide and row['hr'] is not None
                inputs.append({**row,'hr':None if hide else row['hr']})
            for variant in hr.VARIANTS:
                for row in hr.continue_rows(inputs,variant): by_segment[variant][key(row)].append(row)
        for window in windows:
            for variant in hr.VARIANTS:
                selected=[r for r in by_segment[variant][key(window)] if window['window_start_ms']<r['end_ms']<=window['window_end_ms']]
                features=hr.extract(selected,window['window_start_ms'],window['window_end_ms'])
                data[variant].append([np.nan if features[name] is None else features[name] for name in projection.FEATURES])
        for variant in hr.VARIANTS: matrices[scenario+'__'+variant]=np.asarray(data[variant],dtype=float)
        audit[scenario]={'original_observed_hr_bins':int(observed),'artificially_hidden_hr_bins':int(masked),
                         'label_used_for_mask':False,'gap_seconds':gap}
        print('Prepared',scenario,flush=True)
    np.testing.assert_allclose(matrices['original__observed'],X,atol=1e-10,rtol=1e-10,equal_nan=True)
    for scenario in cfg['scenarios']:
        for variant in hr.VARIANTS[1:]:
            a,b=matrices[scenario+'__observed'],matrices[scenario+'__'+variant]
            indices=[i for i,name in enumerate(projection.FEATURES) if name!='hr_mean']
            np.testing.assert_allclose(a[:,indices],b[:,indices],atol=0,rtol=0,equal_nan=True)
    np.savez_compressed(RUN/'features.npz',**matrices)
    write(RUN/'preparation.json',{'baseline_reproduction':'PASS','unchanged_nonmean_features':'PASS',
        'features_sha256':sha(RUN/'features.npz'),'scenarios':audit,
        'observation_bins_not_independent_beats':True})
    return audit


def tune(X,y,rows,groups,seed):
    cfg=config();folds=paired.group_folds(X,y,rows,groups,cfg['inner_folds'],seed)
    candidates=[]
    for c in cfg['lr_c']:
        spec={'name':f'lr_c{c}','family':'logistic','params':{'C':c}}
        oof=np.zeros(len(y))
        for train,held in folds:
            pipe=paired.fit(spec,X[train],y[train],[rows[i] for i in train],seed)
            oof[held]=paired.predict(pipe,X[held])
        threshold,rank=select_threshold(y,oof,rows,paired.protocol()['thresholds'])
        report=paired.metrics(y,oof,rows,threshold)
        candidates.append({'spec':spec,'threshold':threshold,'metrics':report,'rank':rank})
    from fractions import Fraction
    def order(r):
        return (Fraction(r['rank']['cohort_person_ba_exact']),Fraction(r['rank']['stress_f2_exact']),
                Fraction(r['rank']['macro_f1_exact']),-r['metrics']['overall']['brier'])
    return max(candidates,key=order),candidates


def outer(seed,fold_index):
    X,y,rows,groups=begin();cfg=config()
    path=RUN/f'outer/{seed}-{fold_index}.json';predictions=path.with_suffix('.npz')
    if path.exists():
        saved=json.loads(path.read_bytes())
        if sha(predictions)!=saved['predictions_sha256']:raise ValueError('Changed checkpoint')
        return saved
    train,held=paired.group_folds(X,y,rows,groups,cfg['outer_folds'],seed)[fold_index]
    subset=[rows[i] for i in train]
    result={'seed':seed,'fold':fold_index,'audit':paired.audit_split(rows,groups,train,held),'variants':{}}
    saved={'held':held};start=time.perf_counter()
    if sha(RUN/'features.npz')!=json.loads((RUN/'preparation.json').read_bytes())['features_sha256']:
        raise ValueError('Changed feature matrix')
    with np.load(RUN/'features.npz',allow_pickle=False) as features:
        for variant in hr.VARIANTS:
            trainX=features['original__'+variant][train]
            chosen,candidates=tune(trainX,y[train],subset,groups[train],seed+101)
            pipe=paired.fit(chosen['spec'],trainX,y[train],subset,seed)
            result['variants'][variant]={'chosen_spec':chosen['spec'],'threshold':chosen['threshold'],
                'inner_candidates':candidates,'fit_rows':len(train)}
            for scenario in cfg['scenarios']:
                saved[scenario+'__'+variant]=paired.predict(pipe,features[scenario+'__'+variant][held])
            print(f'Outer {seed}/{fold_index}: {variant} done',flush=True)
    result['elapsed_seconds']=time.perf_counter()-start
    predictions.parent.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(predictions,**saved)
    result['predictions_sha256']=sha(predictions);write(path,result)
    return result


def false_high(y,probability,rows):
    tier_by_stream={};previous={};high=np.zeros(len(y),bool)
    for i in sorted(range(len(rows)),key=lambda j:(key(rows[j]),rows[j]['window_end_ms'])):
        stream=key(rows[i]);end=rows[i]['window_end_ms']
        tier=tier_by_stream.get(stream,'NONE') if previous.get(stream)==end-10000 else 'NONE'
        tier=paired.policy_tier(tier,probability[i]);tier_by_stream[stream]=tier;previous[stream]=end
        high[i]=tier=='HIGH'
    return float(np.mean(high[y==0]))


def compare_bootstrap(repeats,variant,rows,groups):
    cfg=config();people=sorted({r['subject_group'] for r in rows})
    cohorts=sorted({r['cohort'] for r in rows})
    owners={r['subject_group']:(groups[i],r['cohort']) for i,r in enumerate(rows)}
    scores={v:{p:float(np.mean([rep['original'][v]['by_subject'][p]['balanced_accuracy'] for rep in repeats]))
               for p in people} for v in ('observed',variant)}
    by_cohort={c:sorted({g for g,cohort in owners.values() if cohort==c}) for c in cohorts}
    rng=np.random.default_rng(cfg['gap_seed']);values=[]
    for _ in range(cfg['bootstrap_iterations']):
        deltas=[]
        for c in cohorts:
            draw=rng.choice(by_cohort[c],len(by_cohort[c]),replace=True)
            members=[p for g in draw for p in people if owners[p]==(g,c)]
            deltas.append(np.mean([scores[variant][p]-scores['observed'][p] for p in members]))
        values.append(float(np.mean(deltas)))
    return {'ci95':list(map(float,np.percentile(values,[2.5,97.5]))),
            'method':'paired linked-component bootstrap within cohort; repeats averaged before resampling',
            'components_by_cohort':{c:len(g) for c,g in by_cohort.items()}}


def summarize():
    X,y,rows,groups=begin();cfg=config();repeats=[]
    for seed in cfg['outer_seeds']:
        values={s:{v:np.full(len(y),np.nan) for v in hr.VARIANTS} for s in cfg['scenarios']}
        thresholds={v:np.full(len(y),np.nan) for v in hr.VARIANTS};seen=np.zeros(len(y),int)
        for fold in range(cfg['outer_folds']):
            path=RUN/f'outer/{seed}-{fold}.json';record=json.loads(path.read_bytes())
            if sha(path.with_suffix('.npz'))!=record['predictions_sha256']:raise ValueError('Changed OOF checkpoint')
            with np.load(path.with_suffix('.npz'),allow_pickle=False) as saved:
                held=saved['held'];seen[held]+=1
                for v in hr.VARIANTS:
                    thresholds[v][held]=record['variants'][v]['threshold']
                    for s in cfg['scenarios']:values[s][v][held]=saved[s+'__'+v]
        if not np.all(seen==1):raise ValueError('Incomplete or repeated OOF observations')
        rep={}
        for scenario in cfg['scenarios']:
            rep[scenario]={}
            for variant in hr.VARIANTS:
                p=values[scenario][variant]
                report=paired.metrics(y,p,rows,thresholds[variant])
                report['false_high_on_label0']=false_high(y,p,rows)
                report['policy']=paired.policy_replay(y,p,rows)
                rep[scenario][variant]=report
        repeats.append(rep)
    def avg(s,v,section,metric):return float(np.mean([r[s][v][section][metric] for r in repeats]))
    mean={}
    for s in cfg['scenarios']:
        mean[s]={}
        for v in hr.VARIANTS:
            mean[s][v]={'primary':float(np.mean([r[s][v]['cohort_equal_participant_balanced_accuracy'] for r in repeats])),
                'overall':{m:avg(s,v,'overall',m) for m in ('accuracy','balanced_accuracy','macro_f1','stress_f1','stress_f2',
                    'stress_recall','false_positive_rate','brier','ece_10bins')},
                'false_high_on_label0':float(np.mean([r[s][v]['false_high_on_label0'] for r in repeats])),
                'cohort_primary':{c:float(np.mean([r[s][v]['by_cohort'][c]['participant_balanced_accuracy'] for r in repeats]))
                                  for c in repeats[0][s][v]['by_cohort']}}
    base=mean['original']['observed'];comparisons={}
    for variant in hr.VARIANTS[1:]:
        current=mean['original'][variant];boot=compare_bootstrap(repeats,variant,rows,groups)
        checks={'primary_gain_at_least_1pp':current['primary']-base['primary']>=cfg['minimum_primary_gain'],
            'paired_ci_lower_positive':boot['ci95'][0]>0,
            'recall_noninferior':current['overall']['stress_recall']>=base['overall']['stress_recall']-cfg['maximum_recall_loss'],
            'specificity_noninferior':current['overall']['false_positive_rate']<=base['overall']['false_positive_rate']+cfg['maximum_specificity_loss'],
            'cohorts_noninferior':all(current['cohort_primary'][c]>=base['cohort_primary'][c]-cfg['maximum_cohort_loss'] for c in base['cohort_primary']),
            'false_high_noninferior':current['false_high_on_label0']<=base['false_high_on_label0']+cfg['maximum_false_high_increase'],
            'gap_scenarios_noninferior':all(mean[s][variant]['primary']>=mean[s]['observed']['primary']-.01 for s in cfg['scenarios'])}
        comparisons[variant]={'delta_primary':current['primary']-base['primary'],'bootstrap':boot,
            'checks':checks,'quality_gate_pass':all(checks.values())}
    verified=protected()==json.loads((RUN/'plan.json').read_bytes())['protected_before']
    if not verified:raise ValueError('Protected production/source changed during experiment')
    qualified=[name for name,value in comparisons.items() if value['quality_gate_pass']]
    report={'format':cfg['format'],'mean_scores':mean,'comparisons':comparisons,
        'repeats':repeats,'decision':'KEEP_CURRENT_PENDING_PROVENANCE' if qualified else 'KEEP_CURRENT_MODEL',
        'offline_qualified_candidates':qualified,
        'reason':'offline candidate needs true-age/provenance validation' if qualified else 'no continuation candidate passed all predeclared quality checks',
        'protected_hashes_unchanged':verified,'production_changed':False,'independent_test_claim':False}
    write(RUN/'report.json',report)
    return report
