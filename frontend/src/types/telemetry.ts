export type EngineeringState = "NORMAL" | "ATTENTION" | "UNCERTAIN" | "CALIBRATING";
export type DataOrigin = "DEVICE" | "SYNTHETIC";

export interface AxisVector {
  x: number;
  y: number;
  z: number;
}

export type QualityReason = "ok" | "warming_up" | "stale" | "no_contact" | "motion" |
  "saturated" | "missing_samples" | "weak_signal" | "calibrating" | "unavailable";
export interface QualityReading { score: number | null; reason: QualityReason; sample_count?: number | null }
export interface MetricQuality {
  method: "engineering-v1" | "engineering-v2";
  window_ms: 8000;
  hr: QualityReading;
  gsr: QualityReading;
  acceleration: QualityReading;
  rotation: QualityReading;
}
export interface LegacyQuality { ppg: number; gsr: number; imu: number }

export type MeasurementState = 'WAITING'|'WARMING'|'READY'|'GRACE'|'WAITING_HR';
export interface InferenceExplanation {
  version: 1; method: 'lr-logit-v1';
  bias: number; hr: number; gsr: number; motion: number; availability: number;
}
export type InferenceLifecycle = {window_seconds:number;next_inference_ms:number;observed_at_boot_ms:number;window_end_boot_ms:number;tier:'NONE'|'MODERATE'|'HIGH'} & (
  {version:1;grace_remaining_ms?:never} | {version:2;grace_remaining_ms:number} |
  {version:3;grace_remaining_ms:number;measurement_id:string;measurement_state:MeasurementState;
   reset_reason:'BOOT'|'OPERATOR'|'WEAR_LOST'|'HR_EXPIRED'|'NEW_SUBJECT'|'SESSION_CHANGED';
   window_start_boot_ms:number;hr_measured_at_boot_ms:number|null;probability_ppm:number|null;model_class:0|1|null}
);

interface TelemetryBase {
  inference?: {sequence:number; evaluated_at_boot_ms:number; nominal_window_ms:60000;
    feature_version:'edge-features-v1'|'shared-stress-1hz-v1'; policy_version:'edge-policy-v1'|'shared-model-v1'|'shared-alert-v2';
    raw_probability:number|null; calibrated_probability:number|null; reason_code:string;
    explanation?: InferenceExplanation|null;
    lifecycle?: InferenceLifecycle|null} | null;
  device_id: string;
  session_id: string | null;
  timestamp_ms: number;
  data_origin: DataOrigin;
  hr_bpm: number | null;
  gsr: {raw: number | null; delta: number | null};
  prediction: {probability: number | null; state: EngineeringState};
  firmware_version: string;
  model_version: string;
}

export type Telemetry = TelemetryBase & (
  | { schema_version: "1.0"; signal_quality: LegacyQuality; movement: { score: number | null } }
  | { schema_version: "1.1"; signal_quality: LegacyQuality; movement: {
      score: number | null;
      acceleration: AxisVector | null;
      angular_velocity: AxisVector | null;
    } }
  | { schema_version: "1.2" | "1.3"; signal_quality: MetricQuality; movement: {
      score: number | null;
      acceleration: AxisVector | null;
      angular_velocity: AxisVector | null;
    } }
);

export interface ChartPoint {
  time: number;
  hr: number | null;
  hrNoContact?: boolean;
  hrMeasuredAtSeconds?: number;
  measurementId?: string;
  measurementState?: MeasurementState;
  gsr: number | null;
  movement: number | null;
  ax: number | null;
  ay: number | null;
  az: number | null;
  gx: number | null;
  gy: number | null;
  gz: number | null;
  probability: number | null;
  predictionState?: EngineeringState;
  calibValidSeconds?: number;
  noContactSeconds?: number;
}

