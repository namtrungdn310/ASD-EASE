"""Explanation follows the same inference, not a guess from the displayed HR."""
import copy
import math

import pytest
from pydantic import ValidationError

from app.schemas.inference import InferenceMetadata
from app.services.ai_report_service import inference_reason


def metadata(**terms):
    explanation = dict(version=1, method='lr-logit-v1', bias=-1., hr=3.,
                       gsr=-2., motion=1., availability=0.) | terms
    z = sum(explanation[key] for key in ('bias', 'hr', 'gsr', 'motion', 'availability'))
    return dict(sequence=1, evaluated_at_boot_ms=60000, nominal_window_ms=60000,
                feature_version='shared-stress-1hz-v1', policy_version='shared-model-v1',
                raw_probability=1/(1+math.exp(-z)), calibrated_probability=None,
                reason_code='PARTIAL_EVIDENCE', explanation=explanation)


def test_explanation_requires_finite_coherent_terms_without_changing_probability():
    data = metadata()
    parsed = InferenceMetadata.model_validate(data)
    assert parsed.raw_probability == data['raw_probability']
    for changes in [{'raw_probability': .99}, {'sequence': 0}, {'raw_probability': None}]:
        with pytest.raises(ValidationError):
            InferenceMetadata.model_validate(data | changes)
    for value in [True, '1', float('nan'), float('inf'), 1e7]:
        bad = copy.deepcopy(data)
        bad['explanation']['hr'] = value
        with pytest.raises(ValidationError):
            InferenceMetadata.model_validate(bad)
    bad = copy.deepcopy(data)
    bad['explanation']['diagnosis'] = 'stress'
    with pytest.raises(ValidationError):
        InferenceMetadata.model_validate(bad)
    for value in [True, 1.0, '1', 2]:
        bad = copy.deepcopy(data)
        bad['explanation']['version'] = value
        with pytest.raises(ValidationError):
            InferenceMetadata.model_validate(bad)


def test_reason_uses_positive_model_effects_and_keeps_missingness_separate():
    assert inference_reason(metadata()) == 'Đóng góp tăng điểm: nhóm nhịp tim và nhóm gia tốc.'
    assert inference_reason(metadata(hr=-1., gsr=3., motion=0.)) == 'Đóng góp tăng điểm: nhóm điện da.'
    assert inference_reason(metadata(hr=-1., gsr=0., motion=0., availability=4.)) == \
        'Đóng góp tăng điểm: độ phủ và điền bù dữ liệu.'
    bad = metadata() | {'raw_probability': .99}
    assert inference_reason(bad) is None
    assert inference_reason({'reason_code': 'PARTIAL_EVIDENCE'}) is None


def test_old_packets_without_explanation_remain_accepted():
    old = metadata()
    del old['explanation']
    parsed = InferenceMetadata.model_validate(old)
    assert parsed.explanation is None
    assert 'explanation' not in parsed.model_dump(mode='json'), 'Do not change digests of old packets with a default null'
    assert 'explanation' in InferenceMetadata.model_validate(metadata()).model_dump(mode='json')
