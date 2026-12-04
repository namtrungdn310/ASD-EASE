"""Guard nested group selection and probability metrics without local data."""
import numpy as np
from sklearn.metrics import brier_score_loss
from src.models import hardening_study as study


def test_brier_uses_probabilities_while_fold_thresholds_only_affect_decisions():
    y=np.array([0,0,1,1]);p=np.array([.2,.45,.55,.8])
    rows=[{'subject_group':f'P{i}','cohort':'synthetic-unit'} for i in range(4)]
    result=study.metrics(y,p,np.array([.3,.5,.5,.7]),rows)
    assert result['accuracy']==1
    assert result['brier']==brier_score_loss(y,p)>0


def test_nested_group_folds_fit_and_threshold_without_held_people(monkeypatch,tmp_path):
    X=np.random.default_rng(71).normal(size=(144,32));X[:,0]=np.arange(144)
    y=np.tile([0,1],72);groups=np.repeat(np.arange(12),12)
    rows=[{'subject_group':str(g),'cohort':'synthetic-unit'} for g in groups]
    monkeypatch.setattr(study,'RUN',tmp_path)
    monkeypatch.setattr(study,'begin',lambda:(X,y,rows,groups))
    real_model=study.model;fits=[];predictions=[]
    class AuditModel:
        def __init__(self,spec):self.pipeline=real_model(spec);self.training=set()
        def fit(self,x,labels,**kwargs):
            self.training=set(x[:,0]);fits.append(self.training)
            return self.pipeline.fit(x,labels,**kwargs)
        def predict_proba(self,x):
            if len(x)>1:
                held=set(x[:,0]);predictions.append(held)
                assert not self.training&held
                train_groups={groups[int(i)] for i in self.training}
                assert not train_groups&{groups[int(i)] for i in held}
            return self.pipeline.predict_proba(x)
    monkeypatch.setattr(study,'model',AuditModel)
    result=study.run_candidate(study.SPECS[0])
    assert len(fits)==12 and len(predictions)==12
    assert len(result['folds'])==3
    assert result['outer_oof_metrics']['brier']==result['brier_oof']
    assert all(f['group_overlap']==0 for f in result['folds'])
