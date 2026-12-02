import type {Telemetry} from "../types/telemetry";
import {
  isRecord,
  isFiniteNumber,
  isNumberInRange,
} from "./validation";

function isAxisVector(value: unknown): boolean {
  return value === null || (isRecord(value) && Object.keys(value).length === 3 &&
    isFiniteNumber(value.x) && isFiniteNumber(value.y) && isFiniteNumber(value.z));
}

function isInference(value: unknown): boolean {
  if(value===null) return true;
  if(!isRecord(value) || ![8,9].includes(Object.keys(value).length)) return false;
  if(Object.keys(value).some(k=>!['sequence','evaluated_at_boot_ms','nominal_window_ms','feature_version','policy_version','raw_probability','calibrated_probability','reason_code','lifecycle'].includes(k)))return false;
  const life=value.lifecycle;
  if(life!=null && (!isRecord(life) || Object.keys(life).length!==6 || life.version!==1 ||
    !Number.isSafeInteger(life.window_seconds) || Number(life.window_seconds)<0 || Number(life.window_seconds)>60 ||
    !Number.isSafeInteger(life.next_inference_ms) || Number(life.next_inference_ms)<0 || Number(life.next_inference_ms)>60000 ||
    !Number.isSafeInteger(life.observed_at_boot_ms) || Number(life.observed_at_boot_ms)<0 ||
    !Number.isSafeInteger(life.window_end_boot_ms) || Number(life.window_end_boot_ms)<0 || Number(life.window_end_boot_ms)>Number(life.observed_at_boot_ms) ||
    !['NONE','MODERATE','HIGH'].includes(String(life.tier))))return false;
  return Number.isSafeInteger(value.sequence) && Number(value.sequence)>=(life?0:1) &&
    Number.isSafeInteger(value.evaluated_at_boot_ms) && Number(value.evaluated_at_boot_ms)>=0 &&
    value.nominal_window_ms===60000 && ['edge-features-v1','shared-stress-1hz-v1'].includes(String(value.feature_version)) &&
    ['edge-policy-v1','shared-model-v1'].includes(String(value.policy_version)) &&
    (value.feature_version==='edge-features-v1'?value.policy_version==='edge-policy-v1':value.policy_version==='shared-model-v1') &&
    [value.raw_probability,value.calibrated_probability].every(v=>v===null||isNumberInRange(v,0,1)) &&
    ['NONE','INSUFFICIENT_HR','REPEATED_IMPACT','QUIET_HAND_GUARD','MULTISENSOR_EVIDENCE','PARTIAL_EVIDENCE'].includes(String(value.reason_code));
}

function isMetricQuality(value: Record<string, unknown>): boolean {
  if (Object.keys(value).length !== 6 || !["engineering-v1", "engineering-v2"].includes(String(value.method)) || value.window_ms !== 8000) return false;
  return ["hr", "gsr", "acceleration", "rotation"].every(key => {
    const reading = value[key];
    if (!isRecord(reading) || !Object.keys(reading).every(key => ["score", "reason", "sample_count"].includes(key)) || typeof reading.reason !== "string") return false;
    if (reading.sample_count !== undefined && reading.sample_count !== null &&
      !(isFiniteNumber(reading.sample_count) && Number.isSafeInteger(reading.sample_count) && reading.sample_count >= 0)) return false;
    const unavailable = ["warming_up", "stale", "calibrating", "unavailable"].includes(reading.reason);
    const available = ["ok", "no_contact", "motion", "saturated", "missing_samples", "weak_signal"].includes(reading.reason);
    return (unavailable && reading.score === null) || (available && isNumberInRange(reading.score, 0, 1));
  });
}

export function isTelemetry(value: unknown): value is Telemetry {
  if (!isRecord(value)) {
    return false;
  }

  const {
    gsr,
    movement,
    signal_quality: quality,
    prediction,
  } = value;

  if (
    !isRecord(gsr) ||
    !isRecord(movement) ||
    !isRecord(quality) ||
    !isRecord(prediction)
  ) {
    return false;
  }

  return (
    (value.schema_version==='1.3' ? isInference(value.inference) : value.inference==null) &&
    (
      (value.schema_version === "1.0" && !("acceleration" in movement) && !("angular_velocity" in movement)) ||
      ((value.schema_version === "1.1" || (value.schema_version === "1.2" || value.schema_version === "1.3")) && isAxisVector(movement.acceleration) && isAxisVector(movement.angular_velocity))
    ) &&
    typeof value.device_id === "string" &&
    value.device_id.length > 0 &&
    value.device_id.length <= 64 &&
    (
      value.session_id === null ||
      (
        typeof value.session_id === "string" &&
        value.session_id.length <= 64
      )
    ) &&
    isNumberInRange(value.timestamp_ms, 0, Number.MAX_SAFE_INTEGER) &&
    Number.isInteger(value.timestamp_ms) &&
    (
      value.data_origin === "DEVICE" ||
      value.data_origin === "SYNTHETIC"
    ) &&
    (
      value.hr_bpm === null ||
      isNumberInRange(value.hr_bpm, 20, 240)
    ) &&
    (
      gsr.raw === null ||
      (
        isNumberInRange(gsr.raw, 0, 4095) &&
        Number.isInteger(gsr.raw)
      )
    ) &&
    (gsr.delta === null || isFiniteNumber(gsr.delta)) &&
    (
      movement.score === null ||
      isNumberInRange(movement.score, 0, 1)
    ) &&
    ((value.schema_version === "1.2" || value.schema_version === "1.3") ? isMetricQuality(quality) :
      Object.keys(quality).length === 3 && isNumberInRange(quality.ppg, 0, 1) &&
      isNumberInRange(quality.gsr, 0, 1) && isNumberInRange(quality.imu, 0, 1)) &&
    (
      prediction.probability === null ||
      isNumberInRange(prediction.probability, 0, 1)
    ) &&
    (
      prediction.state === "NORMAL" ||
      prediction.state === "ATTENTION" ||
      prediction.state === "UNCERTAIN" ||
      prediction.state === "CALIBRATING"
    ) &&
    typeof value.firmware_version === "string" &&
    typeof value.model_version === "string"
  );
}

export function parseTelemetry(text: string): Telemetry | null {
  try {
    const value: unknown = JSON.parse(text);
    return isTelemetry(value) ? value : null;
  } catch {
    return null;
  }
}
