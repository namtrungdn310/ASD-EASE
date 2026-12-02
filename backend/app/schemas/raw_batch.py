"""Raw v1: kiểu chặt, null giữ vị trí, cặp PPG/6 trục IMU cùng mất."""
from typing import Annotated, Literal
from pydantic import Field, StrictFloat, StrictInt, model_validator
from app.schemas.control import Counter, Identifier, WireModel

Rate = Annotated[StrictInt, Field(ge=1, le=1000)]
OpticalSamples = Annotated[list[Annotated[StrictInt, Field(ge=0, le=262143)] | None], Field(min_length=1, max_length=1000)]
AccelerationSamples = Annotated[list[Annotated[StrictInt | StrictFloat, Field(ge=-2, le=2)] | None], Field(min_length=1, max_length=1000)]
RotationSamples = Annotated[list[Annotated[StrictInt | StrictFloat, Field(ge=-250, le=250)] | None], Field(min_length=1, max_length=1000)]

class PPGStream(WireModel):
    sample_rate_hz: Rate
    red: OpticalSamples
    ir: OpticalSamples
    @model_validator(mode="after")
    def slots(self):
        if len(self.red) != len(self.ir) or any((r is None) != (i is None) for r,i in zip(self.red,self.ir)):
            raise ValueError("PPG phải có cặp mẫu/null đồng thời")
        return self

class IMUStream(WireModel):
    sample_rate_hz: Rate
    ax: AccelerationSamples
    ay: AccelerationSamples
    az: AccelerationSamples
    gx: RotationSamples
    gy: RotationSamples
    gz: RotationSamples
    @model_validator(mode="after")
    def slots(self):
        arrays=[self.ax,self.ay,self.az,self.gx,self.gy,self.gz]
        if len({len(a) for a in arrays}) != 1 or any(len({v is None for v in slot}) != 1 for slot in zip(*arrays)):
            raise ValueError("IMU phải có 6 trục/null đồng thời")
        return self

class GSRStream(WireModel):
    sample_rate_hz: Rate
    adc: Annotated[list[Annotated[StrictInt, Field(ge=0,le=4095)] | None], Field(min_length=1,max_length=1000)]

class RawBatch(WireModel):
    schema_version: Literal["1.0"]
    device_id: Identifier
    session_id: Identifier
    batch_id: Counter
    start_timestamp_ms: Counter
    data_origin: Literal["DEVICE","SYNTHETIC"]
    ppg: PPGStream
    imu: IMUStream
    gsr: GSRStream
