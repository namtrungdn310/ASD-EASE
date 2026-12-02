"""Metadata suy luận 1.3: đồng hồ boot độc lập với epoch phiên thu."""
from typing import Annotated, Literal
from pydantic import Field, StrictFloat, StrictInt, model_validator
from app.schemas.control import WireModel, Counter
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

class InferenceMetadata(WireModel):
    sequence: Counter
    evaluated_at_boot_ms: Counter
    nominal_window_ms: Literal[60000]
    feature_version: Literal['edge-features-v1','shared-stress-1hz-v1']
    policy_version: Literal['edge-policy-v1','shared-model-v1']
    raw_probability: Unit | None
    calibrated_probability: Unit | None
    reason_code: Literal['NONE','INSUFFICIENT_HR','REPEATED_IMPACT','QUIET_HAND_GUARD','MULTISENSOR_EVIDENCE','PARTIAL_EVIDENCE']
    lifecycle: AiLifecycle | None = None

    @model_validator(mode='after')
    def version_pair(self):
        expected={'edge-features-v1':'edge-policy-v1','shared-stress-1hz-v1':'shared-model-v1'}
        if expected[self.feature_version]!=self.policy_version:
            raise ValueError('INFERENCE_VERSION_PAIR_MISMATCH')
        if self.lifecycle and self.evaluated_at_boot_ms>self.lifecycle.observed_at_boot_ms:
            raise ValueError('INFERENCE_EVALUATION_IN_FUTURE')
        return self
