"""Prospective v2 threshold selection with exact count-based ranking.

No fitting or file access. Caller must supply development/train OOF only. The
frozen v1 study is not patched or refitted after test exposure.
"""
from collections import defaultdict
from fractions import Fraction
import numpy as np


def select_threshold(y, probability, rows, grid):
    y, probability = np.asarray(y), np.asarray(probability, dtype=float)
    if y.ndim != 1 or y.shape != probability.shape or len(y) != len(rows) or not len(y):
        raise ValueError('Mismatched or empty development inputs')
    if not set(y.tolist()) <= {0,1} or not np.isfinite(probability).all() or np.any((probability<0)|(probability>1)):
        raise ValueError('Expected binary labels and finite probabilities')
    people, cohorts = defaultdict(list), {}
    for i,row in enumerate(rows):
        person,cohort=row['subject_group'],row['cohort']
        if person in cohorts and cohorts[person]!=cohort:raise ValueError('Participant belongs to multiple cohorts')
        people[person].append(i);cohorts[person]=cohort
    best=None
    for threshold in grid:
        if not np.isfinite(threshold) or not 0<=threshold<=1:raise ValueError('Invalid threshold')
        pred=probability>=threshold
        by_cohort=defaultdict(list)
        for person in sorted(people):
            indices=np.array(people[person])
            recalls=[]
            for label in (0,1):
                selected=indices[y[indices]==label]
                if len(selected):recalls.append(Fraction(int(np.sum(pred[selected]==label)),len(selected)))
            by_cohort[cohorts[person]].append(sum(recalls)/len(recalls))
        primary=sum(sum(values)/len(values) for _,values in sorted(by_cohort.items()))/len(by_cohort)
        tp,tn=int(np.sum(pred&(y==1))),int(np.sum(~pred&(y==0)))
        fp,fn=int(np.sum(pred&(y==0))),int(np.sum(~pred&(y==1)))
        f2=Fraction(5*tp,5*tp+4*fn+fp) if 5*tp+4*fn+fp else Fraction(0)
        f1p=Fraction(2*tp,2*tp+fp+fn) if 2*tp+fp+fn else Fraction(0)
        f1n=Fraction(2*tn,2*tn+fp+fn) if 2*tn+fp+fn else Fraction(0)
        t=Fraction(str(float(threshold)))
        key=(primary,f2,(f1p+f1n)/2,-abs(t-Fraction(1,2)),-t)
        if best is None or key>best[0]:best=(key,float(threshold))
    if best is None:raise ValueError('Empty threshold grid')
    return best[1],{'cohort_person_ba_exact':str(best[0][0]),'stress_f2_exact':str(best[0][1]),
        'macro_f1_exact':str(best[0][2]),'floating_sum_order_used_for_ranking':False,
        'model_fitted':False,'frozen_v1_modified':False}
