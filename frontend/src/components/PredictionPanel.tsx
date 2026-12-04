import { useEffect, useRef, useState } from "react";
import { BrainCircuit, RotateCcw } from "lucide-react";
import type { TeacherAlertItem, DeviceAlertTrackerSnapshot } from "../api/alerts";
import type { ChartPoint, EngineeringState, Telemetry } from "../types/telemetry";
import { computeLiveStressEvaluation } from "../utils/stressTier";
import { advancePredictionDuration, predictionDurationSeconds } from '../utils/predictionDuration';
import type { PredictionDurationAnchor } from '../utils/predictionDuration';
import { StateCard } from "./StateCard";
import { PanelTitle } from "./PanelTitle";
import { currentTeacherAlert } from "../utils/currentTeacherAlert";
import { TeacherAlertNotice } from './TeacherAlertNotice';
import { PredictionStatus } from './PredictionStatus';

function formatModelName(modelVersion: string): string {
  if (modelVersion === "wesad_lr_v1_folded" || modelVersion === "wesad_logistic_regression_v1") {
    return "Logistic Regression";
  }
  return modelVersion;
}

export type CountdownAnchor={key:string;deadline:number;deviceDeadline?:number};
export function anchorCountdown(previous:CountdownAnchor|null,telemetry:Telemetry|null,receivedAt:number|null|undefined):CountdownAnchor|null{
  const life=telemetry?.inference?.lifecycle;
  if(life?.version!==3 || receivedAt==null)return null;
  const remaining=life.measurement_state==='GRACE'?life.grace_remaining_ms:life.next_inference_ms;
  if(remaining<=0)return null;
  const key=[telemetry!.device_id,telemetry!.session_id,life.measurement_id,life.measurement_state,
    life.measurement_state==='READY'?telemetry!.inference!.sequence:0].join(':');
  const candidate=receivedAt+remaining;
  const deviceDeadline=life.measurement_state==='GRACE'?life.observed_at_boot_ms+remaining:undefined;
  // A short recovery may happen between two 1Hz packets, so both arrive as
  // GRACE. A later device deadline identifies a new grace episode; network
  // arrival jitter alone must never extend the previous countdown.
  const newGrace=deviceDeadline!=null && previous?.deviceDeadline!=null && deviceDeadline>previous.deviceDeadline+250;
  return {key,deviceDeadline,deadline:previous?.key===key&&!newGrace?Math.min(previous.deadline,candidate):candidate};
}

export function computeCountdown(
  telemetry: Telemetry | null,
  points: ChartPoint[] | undefined,
  live: boolean,
  activeModel: boolean,
  elapsedMs=0
): { countdown: number | null; graceCountdown: number | null; effectiveState?: EngineeringState } {
  if (!live || !activeModel || !telemetry) return { countdown: null, graceCountdown: null };
  const lifecycle=telemetry.inference?.lifecycle;
  if(lifecycle){
    const grace=lifecycle.version!==1 && lifecycle.grace_remaining_ms>0;
    const elapsed=Math.max(0,elapsedMs);
    const graceMs=grace?Math.max(0,lifecycle.grace_remaining_ms!-elapsed):0;
    if(grace && graceMs===0)return {countdown:null,graceCountdown:null,effectiveState:'UNCERTAIN'};
    const nextMs=Math.max(0,lifecycle.next_inference_ms-elapsed);
    return {countdown:grace || telemetry.prediction.state==='UNCERTAIN' || nextMs===0?null:Math.ceil(nextMs/1000),
      graceCountdown:grace?Math.min(5,Math.ceil(graceMs/1000)):null,effectiveState:telemetry.prediction.state};
  }
  const state = telemetry.prediction.state;
  if (state === "UNCERTAIN") return { countdown: null, graceCountdown: null };
  const lastPoint = points && points.length > 0 ? points[points.length - 1] : undefined;

  const isNoContact =
    ((telemetry.schema_version === "1.2" || telemetry.schema_version === "1.3") && telemetry.signal_quality?.hr?.reason === "no_contact") ||
    Boolean(lastPoint?.hrNoContact);
  const hasGracePoint = Boolean(lastPoint?.noContactSeconds && lastPoint.noContactSeconds > 0);

  // Nếu telemetryStream đã xác nhận hết ân hạn (hoặc đang hiệu chuẩn thực sự), xử lý nhánh CALIBRATING trực tiếp
  const explicitlyCalibrating = state === "CALIBRATING" && lastPoint?.calibValidSeconds !== undefined;

  let trailingLen = 0;
  let firstDropTimeSec: number | undefined;
  let priorState: EngineeringState | undefined;
  if (!explicitlyCalibrating && points && points.length > 0) {
    for (let i = points.length - 1; i >= 0; i--) {
      const p = points[i];
      if (p.calibValidSeconds !== undefined) break;
      const pState = p.predictionState;
      if (pState === "UNCERTAIN") break;
      const isTrailingDrop =
        Boolean(p.hrNoContact) ||
        Boolean(p.noContactSeconds && p.noContactSeconds > 0) ||
        (state === "CALIBRATING" && pState === "CALIBRATING");
      if (isTrailingDrop) {
        trailingLen++;
        firstDropTimeSec = p.time;
      } else {
        priorState = pState;
        break;
      }
    }
  }

  const hasPriorActive = priorState === "NORMAL" || priorState === "ATTENTION";
  const elapsedFromFirstDrop =
    lastPoint && firstDropTimeSec !== undefined
      ? Math.max(0, Math.floor(lastPoint.time - firstDropTimeSec)) + 1
      : 0;
  const rawGraceCount =
    lastPoint?.noContactSeconds && lastPoint.noContactSeconds > 0
      ? Math.max(lastPoint.noContactSeconds, elapsedFromFirstDrop)
      : Math.max(trailingLen, elapsedFromFirstDrop);

  const isGraceFromActive =
    !explicitlyCalibrating &&
    (((state === "NORMAL" || state === "ATTENTION") && (isNoContact || hasGracePoint) && rawGraceCount <= 5) ||
      (state === "CALIBRATING" && hasPriorActive && rawGraceCount > 0));

  if (isGraceFromActive || state === "NORMAL" || state === "ATTENTION") {
    const inGrace =
      !explicitlyCalibrating &&
      (isNoContact || hasGracePoint || (state === "CALIBRATING" && hasPriorActive));
    const graceCount = inGrace ? Math.max(1, rawGraceCount || 1) : 0;

    if (inGrace && graceCount > 5) {
      if (isNoContact || (hasGracePoint && telemetry.hr_bpm == null)) {
        return { countdown: null, graceCountdown: null, effectiveState: "UNCERTAIN" };
      }
      return { countdown: 60, graceCountdown: null, effectiveState: "CALIBRATING" };
    }

    const effectiveState: EngineeringState =
      state === "NORMAL" || state === "ATTENTION" ? state : (priorState ?? "NORMAL");
    const graceCountdown = inGrace ? Math.max(1, 5 - Math.max(0, graceCount - 1)) : null;

    if (!points || points.length === 0) return { countdown: 10, graceCountdown, effectiveState };

    const activeEndIdx = Math.max(0, points.length - 1 - (inGrace ? trailingLen : 0));
    let calibEndIdx = -1;
    for (let i = activeEndIdx; i >= 0; i--) {
      const pState = points[i].predictionState;
      if (pState === "CALIBRATING" || (pState === undefined && points[i].probability == null)) {
        calibEndIdx = i;
        break;
      }
    }

    let activeElapsed = 0;
    if (calibEndIdx >= 0) {
      activeElapsed = activeEndIdx - (calibEndIdx + 1);
    } else {
      let lastProbChangeIdx = -1;
      const latestProb = points[activeEndIdx]?.probability;
      for (let i = activeEndIdx - 1; i >= 0; i--) {
        if (points[i].probability !== latestProb) {
          lastProbChangeIdx = i + 1;
          break;
        }
      }
      if (lastProbChangeIdx >= 0) {
        activeElapsed = activeEndIdx - lastProbChangeIdx;
      } else if (telemetry.timestamp_ms != null && Number.isFinite(telemetry.timestamp_ms) && !inGrace) {
        activeElapsed = Math.floor(telemetry.timestamp_ms / 1000) % 10;
      } else {
        activeElapsed = activeEndIdx % 10;
      }
    }

    const stepOffset = ((Math.max(0, activeElapsed) % 10) + 10) % 10;
    const remaining = 10 - stepOffset;
    return { countdown: Math.max(1, Math.min(10, remaining)), graceCountdown, effectiveState };
  }

  if (state === "CALIBRATING") {
    let noContactCount = 0;
    if (lastPoint?.noContactSeconds !== undefined && lastPoint.noContactSeconds > 0) {
      noContactCount = lastPoint.noContactSeconds;
    } else if (isNoContact && points && points.length > 0) {
      for (let i = points.length - 1; i >= 0; i--) {
        if (points[i].hrNoContact) noContactCount++;
        else break;
      }
    }
    if (isNoContact && noContactCount === 0) noContactCount = 1;
    if (isNoContact && noContactCount > 5) {
      return { countdown: null, graceCountdown: null, effectiveState: "UNCERTAIN" };
    }

    if (lastPoint?.calibValidSeconds !== undefined) {
      const validCalibCount = lastPoint.calibValidSeconds;
      const countdown = Math.max(1, 60 - Math.max(0, validCalibCount - 1));
      const graceCountdown = isNoContact ? Math.max(1, 5 - Math.max(0, noContactCount - 1)) : null;
      return { countdown, graceCountdown, effectiveState: "CALIBRATING" };
    }

    let validCalibCount = 0;
    if (points && points.length > 0) {
      for (let i = points.length - 1; i >= 0; i--) {
        const p = points[i];
        const pState = p.predictionState;
        if (pState === "CALIBRATING" || (pState === undefined && p.probability == null)) {
          if (!p.hrNoContact) {
            validCalibCount++;
          }
        } else {
          break;
        }
      }
    }

    const countdown = Math.max(1, 60 - Math.max(0, validCalibCount - 1));
    const graceCountdown = isNoContact ? Math.max(1, 5 - Math.max(0, noContactCount - 1)) : null;
    return { countdown, graceCountdown, effectiveState: "CALIBRATING" };
  }

  return { countdown: null, graceCountdown: null };
}

export function PredictionPanel({
  telemetry,
  points,
  live,
  activeTeacherAlert: providedTeacherAlert,
  pendingConfirmationAlert,
  alertTracker,
  receivedAtMs,
  onAcknowledgeAlert,
  onViewDetails,
  onResetAi,
}: {
  telemetry: Telemetry | null;
  points?: ChartPoint[];
  live: boolean;
  activeTeacherAlert?: TeacherAlertItem | null;
  pendingConfirmationAlert?: TeacherAlertItem | null;
  alertTracker?: DeviceAlertTrackerSnapshot | null;
  receivedAtMs?: number|null;
  onAcknowledgeAlert?: (alertId: string) => Promise<void> | void;
  onViewDetails?: () => void;
  onResetAi?: () => Promise<void> | void;
}) {
  const [resettingAi, setResettingAi] = useState(false);
  const [acknowledging, setAcknowledging] = useState(false);
  const [resetFeedback, setResetFeedback] = useState<{ message: string; error: boolean } | null>(null);
  const deviceId = telemetry?.device_id;
  const currentDevice=useRef(deviceId);currentDevice.current=deviceId;
  const [elapsedMs,setElapsedMs]=useState(0);
  const timerAnchor=useRef<CountdownAnchor|null>(null);
  const durationAnchor = useRef<PredictionDurationAnchor | null>(null);
  useEffect(()=>{
    if(!live || receivedAtMs==null){setElapsedMs(0);return;}
    const refresh=()=>setElapsedMs(Math.max(0,performance.now()-receivedAtMs));
    refresh();const timer=window.setInterval(refresh,250);return()=>window.clearInterval(timer);
  },[live,receivedAtMs]);

  useEffect(() => {
    setResetFeedback(null);
    setResettingAi(false);setAcknowledging(false);
  }, [deviceId]);

  useEffect(() => {
    if (!resetFeedback) return;
    const timer = window.setTimeout(() => setResetFeedback(null), 4000);
    return () => window.clearTimeout(timer);
  }, [resetFeedback]);

  const synthetic = telemetry?.data_origin === "SYNTHETIC";
  const hasModel = telemetry != null && telemetry.model_version !== "none";
  const lifecycle=telemetry?.inference?.lifecycle;
  // A previous support request can remain actionable without becoming the
  // live prediction or restarting audio in a freshly initialized measurement.
  const activeTeacherAlert = currentTeacherAlert(providedTeacherAlert, telemetry, live);
  const confirmationAlert = pendingConfirmationAlert ?? activeTeacherAlert;
  timerAnchor.current=live?anchorCountdown(timerAnchor.current,telemetry,receivedAtMs):null;
  const remaining=lifecycle?.version===3&&lifecycle.measurement_state==='GRACE'?lifecycle.grace_remaining_ms:lifecycle?.next_inference_ms??0;
  const timerCorrection=timerAnchor.current&&receivedAtMs!=null?Math.max(0,receivedAtMs+remaining-timerAnchor.current.deadline):0;
  const countdownElapsed=elapsedMs+timerCorrection;
  const activeModel = Boolean(hasModel || synthetic);
  const { countdown, graceCountdown, effectiveState } = computeCountdown(telemetry, points, live, activeModel,countdownElapsed);
  const inGrace=graceCountdown!=null;
  const note = synthetic ? "Dữ liệu giả lập." : null;
  const displayState = effectiveState ?? telemetry?.prediction.state;
  const baseEval = computeLiveStressEvaluation(telemetry, points, live, activeModel, displayState);
  const trackerMatches=alertTracker?.device_id===deviceId && alertTracker?.session_id===telemetry?.session_id && alertTracker?.fresh!==false &&
    (lifecycle?.version!==3 || (alertTracker?.measurement_id===lifecycle.measurement_id &&
      alertTracker?.model_version===telemetry?.model_version &&
      alertTracker?.feature_version===telemetry?.inference?.feature_version &&
      alertTracker?.policy_version===telemetry?.inference?.policy_version));
  const stressEval=trackerMatches?{...baseEval,highHoldSeconds:alertTracker?.high_hold_seconds??0,
    holdTargetSeconds:alertTracker?.hold_threshold_seconds??10}:baseEval;
  const alert = live && (hasModel || synthetic) && displayState === "ATTENTION";
  durationAnchor.current = advancePredictionDuration(durationAnchor.current, telemetry, stressEval.tier,
    live && activeModel && displayState === 'ATTENTION', inGrace);
  const sincePacketMs = live && receivedAtMs != null ? Math.max(0, performance.now() - receivedAtMs) : 0;
  const durationSeconds = predictionDurationSeconds(durationAnchor.current, sincePacketMs);
  const canResetAi = Boolean(onResetAi && live && hasModel && !synthetic);
  const showEscalationBox =
    Boolean(pendingConfirmationAlert) || live &&
    activeModel &&
    (stressEval.tier === "HIGH" || activeTeacherAlert != null);

  const handleAcknowledge = async () => {
    if (!confirmationAlert || !onAcknowledgeAlert || acknowledging) return;
    setAcknowledging(true);
    try {
      await onAcknowledgeAlert(confirmationAlert.alert_id);
    } finally {
      setAcknowledging(false);
    }
  };

  const handleResetAi = async () => {
    if (!onResetAi || resettingAi) return;
    setResettingAi(true);
    setResetFeedback(null);
    const requestedDevice=deviceId;
    try {
      await onResetAi();
      if(currentDevice.current!==requestedDevice)return;
      setResetFeedback({ message: "Đã đặt lại · hiệu chuẩn 60s.", error: false });
    } catch (error) {
      if(currentDevice.current!==requestedDevice)return;
      const code = error instanceof Error ? error.message : "";
      const message = code === "MQTT_UNAVAILABLE"
        ? "Chưa gửi được lệnh: thiết bị chưa sẵn sàng qua MQTT."
        : "Không thể đặt lại dữ liệu AI. Vui lòng thử lại.";
      setResetFeedback({ message, error: true });
    } finally {
      if(currentDevice.current===requestedDevice)setResettingAi(false);
    }
  };

  return <section className="prediction-panel" aria-labelledby="prediction-heading">
    <div className="prediction-header">
      <PanelTitle id="prediction-heading" icon={BrainCircuit}>Dự đoán AI</PanelTitle>
      <PredictionStatus active={Boolean(live && activeModel && !inGrace &&
        (effectiveState === 'NORMAL' || effectiveState === 'ATTENTION' || effectiveState === 'CALIBRATING') &&
        (lifecycle?.version !== 3 || trackerMatches))} />
    </div>
    <div className="prediction-body">
      <div className="prediction-current">
        <StateCard
          state={displayState}
          stressTier={stressEval.tier}
          probability={displayState==='NORMAL'||displayState==='ATTENTION'?telemetry?.prediction.probability:null}
          durationSeconds={durationSeconds}
          countdown={countdown}
          graceCountdown={graceCountdown}
          modelVersion={telemetry?.model_version}
          live={live}
          synthetic={synthetic}
        />
        {showEscalationBox && <TeacherAlertNotice
          alert={confirmationAlert}
          holdSeconds={stressEval.highHoldSeconds}
          holdTargetSeconds={stressEval.holdTargetSeconds}
          signalLost={Boolean(inGrace)}
          synchronizing={lifecycle?.version === 3 && !trackerMatches}
          waitingForAi={Boolean(alertTracker?.confirmation_pending && stressEval.highHoldSeconds >= 10)}
          busy={acknowledging}
          onAcknowledge={confirmationAlert && onAcknowledgeAlert ? () => void handleAcknowledge() : undefined}
        />}
        {note && <p className="prediction-note">{note}</p>}
        {hasModel && <p className="prediction-model">Mô hình: <span>{formatModelName(telemetry.model_version)}</span></p>}
        {(onResetAi || alert) && <div className="prediction-actions">
          {onResetAi && <button className="prediction-reset-button" type="button" disabled={!canResetAi || resettingAi}
            aria-busy={resettingAi} title={!canResetAi ? "Kết nối thiết bị đang chạy mô hình AI để đặt lại cửa sổ" : "Xóa bộ đệm 60 giây cũ và tính lại cửa sổ AI từ đầu"}
            onClick={handleResetAi}>
            <RotateCcw size={15} aria-hidden="true" />
            <span>{resettingAi ? "Đang đặt lại..." : "Đo lại cửa sổ 60s"}</span>
          </button>}
          {alert && <button className="prediction-details-button" type="button" onClick={onViewDetails}>Xem chi tiết</button>}
        </div>}
        {resetFeedback && <p className="prediction-reset-feedback" role={resetFeedback.error ? "alert" : "status"}
          data-error={resetFeedback.error}>{resetFeedback.message}</p>}
      </div>
    </div>
  </section>;
}
