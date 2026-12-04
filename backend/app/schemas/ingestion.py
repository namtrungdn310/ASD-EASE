"""Kiểm tra telemetry chung HTTP/MQTT, giữ schema người dùng làm tương thích."""
from typing import Annotated, Literal
from pydantic import Field, StrictFloat, StrictInt, model_validator
from app.schemas.control import Counter, Identifier, WireModel
from app.schemas.telemetry import Telemetry
from app.schemas.imu import AxisVector, TelemetryV11
from app.schemas.quality import MetricQuality, TelemetryV12, TelemetryV13
from app.schemas.inference import InferenceMetadata

Number = StrictInt | StrictFloat
Unit = Annotated[Number, Field(ge=0, le=1)]


class GSR(WireModel):
    raw: Annotated[int, Field(strict=True, ge=0, le=4095)] | None = None
    delta: Number | None = None


class Movement(WireModel):
    score: Unit | None = None


class MovementV11(Movement):
    acceleration: AxisVector | None
    angular_velocity: AxisVector | None


class Quality(WireModel):
    ppg: Unit
    imu: Unit
    gsr: Unit


class Prediction(WireModel):
    probability: Unit | None = None
    state: Literal["NORMAL", "ATTENTION", "UNCERTAIN", "CALIBRATING"]


class InboundTelemetry(WireModel):
    schema_version: Literal["1.0", "1.1", "1.2", "1.3"]
    inference: InferenceMetadata | None = None
    device_id: Identifier
    session_id: Identifier | None = None
    timestamp_ms: Counter
    data_origin: Literal["DEVICE", "SYNTHETIC"]
    hr_bpm: Annotated[Number, Field(ge=20, le=240)] | None = None
    gsr: GSR
    movement: Movement | MovementV11
    signal_quality: Quality | MetricQuality
    prediction: Prediction
    firmware_version: str = Field(min_length=1, max_length=64)
    model_version: str = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def no_fabricated_device_prediction(self):
        if (self.schema_version != "1.0") != isinstance(self.movement, MovementV11):
            raise ValueError("Telemetry1.1 cần acceleration/angular_velocity; telemetry1.0 không có hai trường này")
        if (self.schema_version in {"1.2", "1.3"}) != isinstance(self.signal_quality, MetricQuality):
            raise ValueError("Telemetry1.2 cần điểm chất lượng engineering-v1/v2; bản cũ giữ cấu trúc cũ")
        if self.data_origin == "DEVICE" and self.model_version == "none":
            if self.prediction.probability is not None or self.prediction.state not in {"UNCERTAIN", "CALIBRATING"}:
                raise ValueError("DEVICE chưa có mô hình không được tự gán dự đoán")
        if self.schema_version != '1.3' and self.inference is not None:
            raise ValueError('Inference metadata requires schema 1.3')
        if self.inference:
            if self.model_version=='none':
                raise ValueError('Inference identity requires a model')
            if self.inference.sequence==0 and (self.inference.lifecycle is None or
                    self.prediction.probability is not None or self.inference.raw_probability is not None or
                    self.inference.calibrated_probability is not None or self.prediction.state not in {'CALIBRATING','UNCERTAIN'}):
                raise ValueError('Sequence zero is reserved for authoritative warmup')
            life=self.inference.lifecycle
            if life is not None and life.version==3:
                active=self.prediction.state in {'NORMAL','ATTENTION'}
                if active != (self.prediction.probability is not None):
                    raise ValueError('MEASUREMENT_PREDICTION_MISMATCH')
                if life.measurement_state=='READY' and not active:
                    raise ValueError('READY_WITHOUT_INFERENCE')
                if life.measurement_state=='READY' and getattr(getattr(self.signal_quality,'hr',None),'reason',None)=='no_contact':
                    raise ValueError('READY_WITHOUT_CONTACT')
                if active:
                    if (life.measurement_state not in {'READY','GRACE'} or life.window_seconds!=60 or
                        life.window_end_boot_ms<60000 or self.inference.sequence==0 or
                        life.probability_ppm is None or life.model_class is None or
                        abs(self.prediction.probability-life.probability_ppm/1000000)>0.000001):
                        raise ValueError('ACTIVE_INFERENCE_INVALID')
                    if (self.prediction.state=='NORMAL') != (life.tier=='NONE'):
                        raise ValueError('PREDICTION_TIER_MISMATCH')
                    p=life.probability_ppm
                    if not {'NONE':p<800000,'MODERATE':650000<p<900000,'HIGH':p>850000}[life.tier]:
                        raise ValueError('POLICY_TIER_PROBABILITY_MISMATCH')
                elif life.tier!='NONE' or life.probability_ppm is not None or life.model_class is not None:
                    raise ValueError('INACTIVE_WITH_POLICY_RESULT')
                if self.hr_bpm is not None and (life.hr_measured_at_boot_ms is None or
                    life.observed_at_boot_ms-life.hr_measured_at_boot_ms>3000):
                    raise ValueError('STALE_HR_AS_NEW_MEASUREMENT')
        return self

    def telemetry(self):
        model = {"1.0": Telemetry, "1.1": TelemetryV11, "1.2": TelemetryV12, "1.3":TelemetryV13}[self.schema_version]
        value=self.model_dump()
        if self.schema_version!='1.3': value.pop('inference',None)
        return model.model_validate(value)
