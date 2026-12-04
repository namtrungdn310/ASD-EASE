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

const counter=(v:unknown):v is number=>Number.isSafeInteger(v) && Number(v)>=0;
function isInference(value: unknown): boolean {
  if(value===null)return true;
  if(!isRecord(value) || ![8,9,10].includes(Object.keys(value).length) ||
    Object.keys(value).some(k=>!['sequence','evaluated_at_boot_ms','nominal_window_ms','feature_version','policy_version','raw_probability','calibrated_probability','reason_code','lifecycle','explanation'].includes(k)))return false;
  if(value.explanation!=null){
    const e=value.explanation, terms=['bias','hr','gsr','motion','availability'];
    if(!isRecord(e) || Object.keys(e).length!==7 || Object.keys(e).some(k=>!['version','method',...terms].includes(k)) ||
      e.version!==1 || e.method!=='lr-logit-v1' || !terms.every(k=>isNumberInRange(e[k],-1e6,1e6)) ||
      value.feature_version!=='shared-stress-1hz-v1' || !counter(value.sequence) || value.sequence===0 ||
      !isNumberInRange(value.raw_probability,0,1))return false;
    const z=terms.reduce((sum,k)=>sum+Number(e[k]),0);
    const probability=z>=0?1/(1+Math.exp(-z)):Math.exp(z)/(1+Math.exp(z));
    if(Math.abs(probability-Number(value.raw_probability))>.0001)return false;
  }
  const life=value.lifecycle;
  if(life!=null){
    if(!isRecord(life) || ![1,2,3].includes(life.version as number))return false;
    const keys=['version','window_seconds','next_inference_ms','observed_at_boot_ms','window_end_boot_ms','tier',
      ...(life.version!==1?['grace_remaining_ms']:[]),
      ...(life.version===3?['measurement_id','measurement_state','reset_reason','window_start_boot_ms','hr_measured_at_boot_ms','probability_ppm','model_class']:[])];
    if(Object.keys(life).length!==keys.length || Object.keys(life).some(k=>!keys.includes(k)) ||
      !counter(life.window_seconds) || life.window_seconds>60 || !counter(life.next_inference_ms) || life.next_inference_ms>60000 ||
      !counter(life.observed_at_boot_ms) || !counter(life.window_end_boot_ms) || life.window_end_boot_ms>life.observed_at_boot_ms ||
      Number(life.window_end_boot_ms)>Number(value.evaluated_at_boot_ms) || Number(value.evaluated_at_boot_ms)>life.observed_at_boot_ms ||
      !['NONE','MODERATE','HIGH'].includes(String(life.tier)))return false;
    if(life.version!==1 && (!counter(life.grace_remaining_ms) || life.grace_remaining_ms>5200))return false;
    if(life.version===3 && (
      typeof life.measurement_id!=='string' || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(life.measurement_id) ||
      !['WAITING','WARMING','READY','GRACE','WAITING_HR'].includes(String(life.measurement_state)) ||
      !['BOOT','OPERATOR','WEAR_LOST','HR_EXPIRED','NEW_SUBJECT','SESSION_CHANGED'].includes(String(life.reset_reason)) ||
      life.window_start_boot_ms!==Math.max(0,life.window_end_boot_ms-60000) ||
      (life.hr_measured_at_boot_ms!==null && (!counter(life.hr_measured_at_boot_ms) || life.hr_measured_at_boot_ms>life.observed_at_boot_ms)) ||
      (life.probability_ppm!==null && (!counter(life.probability_ppm) || life.probability_ppm>1000000)) ||
      ![null,0,1].includes(life.model_class as null|number) ||
      (life.measurement_state==='GRACE')!==(Number(life.grace_remaining_ms)>0) ||
      (life.measurement_state==='WAITING' && (life.window_seconds!==0 || life.next_inference_ms!==0))))return false;
  }
  const pair=value.feature_version==='edge-features-v1'?value.policy_version==='edge-policy-v1':
    value.feature_version==='shared-stress-1hz-v1' && ['shared-model-v1','shared-alert-v2'].includes(String(value.policy_version));
  return counter(value.sequence) && (life!=null || value.sequence>0) && counter(value.evaluated_at_boot_ms) &&
    value.nominal_window_ms===60000 && pair &&
    (value.policy_version==='shared-alert-v2')===(isRecord(life)&&life.version===3) &&
    [value.raw_probability,value.calibrated_probability].every(v=>v===null||isNumberInRange(v,0,1)) &&
    ['NONE','INSUFFICIENT_HR','REPEATED_IMPACT','QUIET_HAND_GUARD','MULTISENSOR_EVIDENCE','PARTIAL_EVIDENCE'].includes(String(value.reason_code));
}
function coherentMeasurement(t:Record<string,unknown>):boolean {
  const meta=t.inference;if(!isRecord(meta)||!isRecord(meta.lifecycle)||meta.lifecycle.version!==3)return true;
  const l=meta.lifecycle,p=t.prediction;if(!isRecord(p))return false;
  const active=['NORMAL','ATTENTION'].includes(String(p.state));
  if(active!==(p.probability!==null) || (l.measurement_state==='READY'&&!active))return false;
  const quality=t.signal_quality;
  if(l.measurement_state==='READY'&&isRecord(quality)&&isRecord(quality.hr)&&quality.hr.reason==='no_contact')return false;
  if(active){
    if(!['READY','GRACE'].includes(String(l.measurement_state)) || l.window_seconds!==60 || Number(l.window_end_boot_ms)<60000 ||
      Number(meta.sequence)<1 || l.probability_ppm===null || l.model_class===null ||
      Math.abs(Number(p.probability)-Number(l.probability_ppm)/1000000)>.000001 || (p.state==='NORMAL')!==(l.tier==='NONE'))return false;
    const q=Number(l.probability_ppm);
    if(!(l.tier==='NONE'?q<800000:l.tier==='MODERATE'?q>650000&&q<900000:q>850000))return false;
  }else if(l.tier!=='NONE'||l.probability_ppm!==null||l.model_class!==null)return false;
  return t.hr_bpm===null || (counter(l.hr_measured_at_boot_ms)&&Number(l.observed_at_boot_ms)-l.hr_measured_at_boot_ms<=3000);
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
    (value.schema_version==='1.3' ? isInference(value.inference) : value.inference==null) && coherentMeasurement(value) &&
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
