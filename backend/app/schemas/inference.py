"""Metadata suy luận 1.3: đồng hồ boot độc lập với epoch phiên thu."""
from typing import Annotated, Literal
import math
from pydantic import Field, StrictFloat, StrictInt, model_serializer, model_validator
from app.schemas.control import WireModel, Counter, Identifier
Unit = Annotated[StrictInt | StrictFloat, Field(ge=0,le=1)]

class AiLifecycle(WireModel):
    version: Literal[1]
    window_seconds: Annotated[StrictInt, Field(ge=0,le=60)]
    next_inference_ms: Annotated[StrictInt, Field(ge=0,le=60000)]
    observed_at_boot_ms: Counter
    window_end_boot_ms: Counter
    tier: Literal['NONE','MODERATE','HIGH']

    @model_validator(mode='after')
    def timeline(self):
        if self.window_end_boot_ms>self.observed_at_boot_ms:
            raise ValueError('INFERENCE_WINDOW_IN_FUTURE')
        return self

class AiLifecycleV2(AiLifecycle):
    version: Literal[2]
    grace_remaining_ms: Annotated[StrictInt, Field(ge=0, le=5200)]

class AiLifecycleV3(AiLifecycleV2):
    version: Literal[3]
    measurement_id: Identifier
    measurement_state: Literal['WAITING','WARMING','READY','GRACE','WAITING_HR']
    reset_reason: Literal['BOOT','OPERATOR','WEAR_LOST','HR_EXPIRED','NEW_SUBJECT','SESSION_CHANGED']
    window_start_boot_ms: Counter
    hr_measured_at_boot_ms: Counter | None
    probability_ppm: Annotated[StrictInt, Field(ge=0, le=1000000)] | None
    model_class: Annotated[StrictInt, Field(ge=0, le=1)] | None

    @model_validator(mode='after')
    def measurement_timeline(self):
        if self.window_start_boot_ms != max(0,self.window_end_boot_ms-60000):
            raise ValueError('INFERENCE_WINDOW_START_MISMATCH')
        if self.hr_measured_at_boot_ms is not None and self.hr_measured_at_boot_ms>self.observed_at_boot_ms:
            raise ValueError('HR_MEASUREMENT_IN_FUTURE')
        if (self.measurement_state=='GRACE') != (self.grace_remaining_ms>0):
            raise ValueError('MEASUREMENT_GRACE_MISMATCH')
        if self.measurement_state=='WAITING' and (self.window_seconds or self.next_inference_ms):
            raise ValueError('WAITING_WITH_ACTIVE_WINDOW')
        return self

LogitTerm = Annotated[StrictInt | StrictFloat, Field(ge=-1e6, le=1e6)]


class InferenceExplanation(WireModel):
    """Đóng góp tuyến tính so với mốc chuẩn hóa của tập train, không phải tỷ lệ %."""
    version: Annotated[StrictInt, Field(ge=1, le=1)]
    method: Literal['lr-logit-v1']
    bias: LogitTerm
    hr: LogitTerm
    gsr: LogitTerm
    motion: LogitTerm
    availability: LogitTerm

    def probability(self):
        z = self.bias + self.hr + self.gsr + self.motion + self.availability
        return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


class InferenceMetadata(WireModel):
    sequence: Counter
    evaluated_at_boot_ms: Counter
    nominal_window_ms: Literal[60000]
    feature_version: Literal['edge-features-v1','shared-stress-1hz-v1']
    policy_version: Literal['edge-policy-v1','shared-model-v1','shared-alert-v2']
    raw_probability: Unit | None
    calibrated_probability: Unit | None
    reason_code: Literal['NONE','INSUFFICIENT_HR','REPEATED_IMPACT','QUIET_HAND_GUARD','MULTISENSOR_EVIDENCE','PARTIAL_EVIDENCE']
    explanation: InferenceExplanation | None = None
    lifecycle: Annotated[AiLifecycle | AiLifecycleV2 | AiLifecycleV3, Field(discriminator='version')] | None = None

    @model_serializer(mode='wrap')
    def serialize_optional_explanation(self, handler):
        value = handler(self)
        if self.explanation is None:
            value.pop('explanation', None)
        return value

    @model_validator(mode='after')
    def version_pair(self):
        if self.explanation is not None and (self.feature_version != 'shared-stress-1hz-v1' or
                self.sequence == 0 or self.raw_probability is None or
                abs(self.explanation.probability() - self.raw_probability) > .0001):
            raise ValueError('INFERENCE_EXPLANATION_MISMATCH')
        expected={'edge-features-v1':{'edge-policy-v1'},'shared-stress-1hz-v1':{'shared-model-v1','shared-alert-v2'}}
        if self.policy_version not in expected[self.feature_version]:
            raise ValueError('INFERENCE_VERSION_PAIR_MISMATCH')
        if self.lifecycle and self.evaluated_at_boot_ms>self.lifecycle.observed_at_boot_ms:
            raise ValueError('INFERENCE_EVALUATION_IN_FUTURE')
        if self.lifecycle and self.lifecycle.window_end_boot_ms>self.evaluated_at_boot_ms:
            raise ValueError('INFERENCE_WINDOW_AFTER_EVALUATION')
        if (self.policy_version=='shared-alert-v2') != isinstance(self.lifecycle,AiLifecycleV3):
            raise ValueError('INFERENCE_LIFECYCLE_POLICY_MISMATCH')
        return self
