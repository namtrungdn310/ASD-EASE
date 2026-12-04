"""Bounded retrospective nested-group comparison; preserves studies07-13."""
from pathlib import Path
import hashlib
import json
import time
from collections import Counter
import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import balanced_accuracy_score,f1_score,recall_score,accuracy_score,brier_score_loss,confusion_matrix
from src.models.final_refit import load_all
from src.feature_extraction.grouped_split import components

ROOT=Path(__file__).resolve().parents[2]
RUN=ROOT/'models/system-hardening-study-v2'
SPECS=[{'name':f'lr_c{c}','family':'lr','C':c} for c in (.3,3,10)]+[
    {'name':f'extra_{n}_{d}_{leaf}','family':'extra','n_estimators':n,'max_depth':d,'min_samples_leaf':leaf}
    for n,d,leaf in ((32,4,8),(64,5,10),(96,7,5))]
THRESHOLDS=(.3,.4,.44,.5,.6,.7)

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def begin():
    X,y,rows=load_all()
    ownership={r['window_id']:c['component_id'] for c in components(rows) for r in c['rows']}
    groups=np.array([ownership[r['window_id']] for r in rows])
    plan={'scope':'RETROSPECTIVE_ALREADY_EXPOSED_DATA_NOT_INDEPENDENT_TEST',
          'recipe_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
          'window_ids_sha256':hashlib.sha256(json.dumps([r['window_id'] for r in rows]).encode()).hexdigest(),
          'outer_splits':3,'inner_splits':3,'seed':20261203,'rows':len(rows),
          'groups':len(set(groups)),'specs':SPECS,'thresholds':THRESHOLDS,
          'new_participant_data_required':False,'production_changed':False}
    old=RUN/'plan.json'
    if old.exists() and json.loads(old.read_text())!=json.loads(json.dumps(plan)):
        raise ValueError('Frozen run differs; create a new version')
    write(old,plan)
    return X,y,rows,groups

def model(spec):
    estimator=(LogisticRegression(C=spec['C'],max_iter=3000,random_state=20261203) if spec['family']=='lr' else
               ExtraTreesClassifier(**{k:v for k,v in spec.items() if k not in ('name','family')},random_state=20261203,n_jobs=1))
    return Pipeline([('imputer',SimpleImputer(strategy='median',keep_empty_features=True,add_indicator=True)),
                     ('scaler',StandardScaler() if spec['family']=='lr' else 'passthrough'),('model',estimator)])

def weights(y,rows):
    people=Counter(r['subject_group'] for r in rows);classes=Counter(map(int,y))
    w=np.array([1/(people[r['subject_group']]*classes[int(label)]) for label,r in zip(y,rows)])
    return w/w.mean()

def metrics(y,p,threshold,rows):
    pred=p>=threshold;tn,fp,fn,tp=confusion_matrix(y,pred,labels=[0,1]).ravel()
    cohort={}
    for name in sorted({r['cohort'] for r in rows}):
        idx=np.array([i for i,r in enumerate(rows) if r['cohort']==name])
        cohort[name]={'windows':len(idx),'accuracy':float(accuracy_score(y[idx],pred[idx])),
            'stress_recall':float(recall_score(y[idx],pred[idx],zero_division=0)) if np.any(y[idx]==1) else None}
    people=[]
    for person in sorted({r['subject_group'] for r in rows}):
        idx=np.array([i for i,r in enumerate(rows) if r['subject_group']==person])
        people.append({'subject_group':person,'windows':len(idx),'accuracy':float(accuracy_score(y[idx],pred[idx]))})
    return {'accuracy':float(accuracy_score(y,pred)),'balanced_accuracy':float(balanced_accuracy_score(y,pred)),
        'stress_f1':float(f1_score(y,pred,zero_division=0)),'macro_f1':float(f1_score(y,pred,average='macro',zero_division=0)),
        'stress_recall':float(tp/(tp+fn)) if tp+fn else 0.,'false_positive_rate':float(fp/(fp+tn)) if fp+tn else 0.,
        'brier':float(brier_score_loss(y,p)),'cohorts':cohort,'people':people,
        'person_mean_accuracy':float(np.mean([item['accuracy'] for item in people]))}

def run_candidate(spec):
    X,y,rows,groups=begin();path=RUN/(spec['name']+'.json')
    if path.exists():return json.loads(path.read_text())
    outer=StratifiedGroupKFold(3,shuffle=True,random_state=20261203)
    oof=np.zeros(len(y));threshold_by_row=np.zeros(len(y));folds=[];latencies=[]
    for fold,(train,held) in enumerate(outer.split(X,y,groups)):
        assert not set(groups[train])&set(groups[held])
        if len(set(y[train]))<2 or len(set(y[held]))<2:raise ValueError('Fold lacks a class')
        inner_p=np.zeros(len(train))
        for tr,va in StratifiedGroupKFold(3,shuffle=True,random_state=20261204).split(X[train],y[train],groups[train]):
            assert not set(groups[train[tr]])&set(groups[train[va]])
            pipe=model(spec);fit=train[tr]
            pipe.fit(X[fit],y[fit],model__sample_weight=weights(y[fit],[rows[i] for i in fit]))
            inner_p[va]=pipe.predict_proba(X[train[va]])[:,1]
        threshold=max(THRESHOLDS,key=lambda t:(f1_score(y[train],inner_p>=t,average='macro'),balanced_accuracy_score(y[train],inner_p>=t),-abs(t-.5)))
        pipe=model(spec);pipe.fit(X[train],y[train],model__sample_weight=weights(y[train],[rows[i] for i in train]))
        p=pipe.predict_proba(X[held])[:,1];oof[held]=p;threshold_by_row[held]=threshold
        for _ in range(30):
            started=time.perf_counter_ns();pipe.predict_proba(X[held[:1]]);latencies.append((time.perf_counter_ns()-started)/1e6)
        folds.append({'fold':fold,'threshold_from_inner_only':threshold,'train_rows':len(train),'held_rows':len(held),
            'group_overlap':0,'preprocessing_fit_rows':len(train),'metrics':metrics(y[held],p,threshold,[rows[i] for i in held])})
        print(spec['name'],'fold',fold,'complete',flush=True)
    report={'spec':spec,'folds':folds,'outer_oof_metrics':metrics(y,oof,threshold_by_row,rows),
        'brier_oof':float(brier_score_loss(y,oof)),'latency_ms_p50':float(np.median(latencies)),
        'latency_ms_p95':float(np.percentile(latencies,95)),'independent_test_claim':False}
    write(path,report);return report

def summarize():
    reports=[json.loads((RUN/(s['name']+'.json')).read_text()) for s in SPECS]
    reports.sort(key=lambda r:(r['outer_oof_metrics']['macro_f1'],r['outer_oof_metrics']['stress_f1'],-r['latency_ms_p95']),reverse=True)
    result={'scope':'retrospective comparison, not an independent accuracy guarantee','ranking':reports,
            'best_retrospective_candidate':reports[0]['spec']['name'],'locked_final_refit_changed':False}
    write(RUN/'summary.json',result)
    return [{'model':r['spec']['name'],**{k:v for k,v in r['outer_oof_metrics'].items() if k not in ('cohorts','people')},'p95_ms':r['latency_ms_p95']} for r in reports]
