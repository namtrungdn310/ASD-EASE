"""Offline compatibility check; never gates sensor acquisition or live inference."""
from __future__ import annotations


def training_compatibility(manifests):
    reasons=[]
    if not manifests:return {'compatible':False,'reasons':['NO_FEATURE_SOURCES']}
    required=('feature_version','feature_contract_sha256','preprocessing_version')
    for key in required:
        values=[m.get(key) for m in manifests]
        if any(not isinstance(v,str) or not v for v in values):reasons.append('MISSING_'+key.upper())
        elif len(set(values))!=1:reasons.append('MIXED_'+key.upper())
    for m in manifests:
        if m.get('input_evidence')!='verified_for_declared_projection':
            reasons.append('UNVERIFIED_PROJECTION:'+str(m.get('source','unknown')))
    return {'compatible':not reasons,'reasons':reasons}


def require_training_compatibility(manifests):
    result=training_compatibility(manifests)
    if not result['compatible']:
        raise ValueError('Feature sources are not ready for a shared training matrix: '+', '.join(result['reasons']))
    return result
