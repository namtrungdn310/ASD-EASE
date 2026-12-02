"""Annotation contracts, independent of routing and snapshot storage."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator


class LabelInterval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    start_ms: int = Field(ge=0, le=2**53-1)
    end_ms: int = Field(ge=1, le=2**53-1)
    label: StrictInt = Field(ge=0,le=1)
    context: Literal["rest", "active", "stress_mild", "stress_high"]


class AnnotationRevision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    subject_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    expected_revision: int = Field(ge=0)
    intervals: list[LabelInterval] = Field(min_length=1, max_length=100)
    source: Literal["operator_observation", "self_report", "protocol_task"]
    reason: str = Field(min_length=1, max_length=500)

    @field_validator('reason')
    @classmethod
    def meaningful_reason(cls,value):
        if not value.strip():raise ValueError('Reason must not be blank')
        return value.strip()
