import { useEffect, useRef, useState } from "react";
import { BellRing, BrainCircuit, CheckCircle2, RotateCcw, ShieldAlert } from "lucide-react";
import type { TeacherAlertItem, DeviceAlertTrackerSnapshot } from "../api/alerts";
import type { ChartPoint, EngineeringState, Telemetry } from "../types/telemetry";
import { formatChartTime } from "../utils/chartFormat";
import { computeLiveStressEvaluation, MODERATE_ENTER_THRESHOLD } from "../utils/stressTier";
import { StateCard } from "./StateCard";
import { PanelTitle } from "./PanelTitle";

function pointPredictionState(point: ChartPoint): EngineeringState | undefined {
  if (point.predictionState) return point.predictionState;
  if (point.probability != null) return point.probability >= MODERATE_ENTER_THRESHOLD ? "ATTENTION" : "NORMAL";
  return undefined;
}

function activePredictionPeriod(telemetry: Telemetry | null, points: ChartPoint[] | undefined, live: boolean, activeModel: boolean, effectiveState?: EngineeringState): string | null {
  const state = effectiveState ?? telemetry?.prediction.state;
  const life=telemetry?.inference?.lifecycle;
  if(live && activeModel && telemetry && life?.version===3 && (state==='NORMAL'||state==='ATTENTION')){
    const start=telemetry.timestamp_ms-(life.observed_at_boot_ms-life.window_start_boot_ms);
    const end=telemetry.timestamp_ms-(life.observed_at_boot_ms-life.window_end_boot_ms);
    return start>=0 && end>start?`${formatChartTime(start/1000)} – ${formatChartTime(end/1000)}`:null;
  }
  if (!live || !activeModel || (state !== "NORMAL" && state !== "ATTENTION") || !points || points.length < 2) {
    return null;
  }
  let startIdx = points.length - 1;
  while (startIdx > 0 && (points[startIdx].hrNoContact || (points[startIdx].calibValidSeconds === undefined && points[startIdx].predictionState !== state))) {
    startIdx--;
  }
  if (pointPredictionState(points[startIdx]) !== state) return null;
  while (startIdx > 0 && pointPredictionState(points[startIdx - 1]) === state) {
    startIdx--;
  }
  const startTime = points[startIdx].time;
  const endTime = points[points.length - 1].time;
  if (!Number.isFinite(startTime) || !Number.isFinite(endTime) || endTime <= startTime) {
    return null;
  }
  return `${formatChartTime(startTime)} – ${formatChartTime(endTime)}`;
}

function formatModelName(modelVersion: string): string {
  if (modelVersion === "wesad_lr_v1_folded" || modelVersion === "wesad_logistic_regression_v1") {
    return "Logistic Regression";
  }
  return modelVersion;
}

export type CountdownAnchor={key:string;deadline:number};
export function anchorCountdown(previous:CountdownAnchor|null,telemetry:Telemetry|null,receivedAt:number|null|undefined):CountdownAnchor|null{
  const life=telemetry?.inference?.lifecycle;
  if(life?.version!==3 || receivedAt==null)return null;
  const remaining=life.measurement_state==='GRACE'?life.grace_remaining_ms:life.next_inference_ms;
  if(remaining<=0)return null;
  const key=[telemetry!.device_id,telemetry!.session_id,life.measurement_id,life.measurement_state,
    life.measurement_state==='READY'?telemetry!.inference!.sequence:0].join(':');
  const candidate=receivedAt+remaining;
  return {key,deadline:previous?.key===key?Math.min(previous.deadline,candidate):candidate};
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
  activeTeacherAlert,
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
  timerAnchor.current=live?anchorCountdown(timerAnchor.current,telemetry,receivedAtMs):null;
  const remaining=lifecycle?.version===3&&lifecycle.measurement_state==='GRACE'?lifecycle.grace_remaining_ms:lifecycle?.next_inference_ms??0;
  const timerCorrection=timerAnchor.current&&receivedAtMs!=null?Math.max(0,receivedAtMs+remaining-timerAnchor.current.deadline):0;
  const countdownElapsed=elapsedMs+timerCorrection;
  const waitingForWear=lifecycle && lifecycle.version!==1 && telemetry?.prediction.state==='UNCERTAIN' && lifecycle.window_seconds===0;
  const inGrace=lifecycle && lifecycle.version!==1 && lifecycle.grace_remaining_ms>countdownElapsed;
  const status = !telemetry ? "Chờ dữ liệu" : !synthetic && !hasModel ? "Chưa có mô hình" : !live ? "Tạm ngưng" : synthetic ? "Giả lập" : inGrace ? "Tạm mất tín hiệu" : waitingForWear ? "Chờ đo" : lifecycle?.version===3&&['WAITING_HR','GRACE'].includes(lifecycle.measurement_state)?'Chờ tín hiệu':lifecycle?.version===3&&lifecycle.measurement_state==='WARMING'?'Đang hiệu chuẩn':"Đang hoạt động";
  const note = synthetic ? "Dữ liệu giả lập." : null;
  const activeModel = Boolean(hasModel || synthetic);
  const { countdown, graceCountdown, effectiveState } = computeCountdown(telemetry, points, live, activeModel,countdownElapsed);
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
  const period = activePredictionPeriod(telemetry, points, live, activeModel, displayState);
  const canResetAi = Boolean(onResetAi && live && hasModel && !synthetic);
  const showEscalationBox =
    live &&
    activeModel &&
    (stressEval.tier === "MODERATE" || stressEval.tier === "HIGH" || activeTeacherAlert != null);
  const holdProgressPct = Math.min(100, Math.round((stressEval.highHoldSeconds / stressEval.holdTargetSeconds) * 100));
  const alertFired = Boolean(activeTeacherAlert);

  const handleAcknowledge = async () => {
    if (!activeTeacherAlert || !onAcknowledgeAlert || acknowledging) return;
    setAcknowledging(true);
    try {
      await onAcknowledgeAlert(activeTeacherAlert.alert_id);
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
      <span className="prediction-status" data-active={live && (hasModel || synthetic)} data-waiting-for-wear={status === "Chờ đo"}>{status}</span>
    </div>
    <div className="prediction-body">
      <div className="prediction-current">
        <StateCard
          state={displayState}
          stressTier={stressEval.tier}
          probability={displayState==='NORMAL'||displayState==='ATTENTION'?telemetry?.prediction.probability:null}
          period={period}
          countdown={countdown}
          graceCountdown={graceCountdown}
          modelVersion={telemetry?.model_version}
          live={live}
          synthetic={synthetic}
        />
        {showEscalationBox && (
          <div
            className="teacher-escalation-box"
            data-tier={alertFired ? "ALERTED" : stressEval.tier}
            data-acked={Boolean(activeTeacherAlert?.acknowledged)}
            role="status"
            aria-live="polite"
          >
            {activeTeacherAlert?.acknowledged ? (
              <div className="teacher-escalation-row">
                <CheckCircle2 size={16} aria-hidden="true" />
                <div>
                  <strong>Giáo viên đã tiếp nhận hỗ trợ</strong>
                  <p>Xác nhận bởi {activeTeacherAlert.acknowledged_by ?? "Giáo viên"}.</p>
                </div>
              </div>
            ) : alertFired ? (
              <div className="teacher-escalation-stack">
                <div className="teacher-escalation-row">
                  <BellRing size={16} aria-hidden="true" />
                  <div>
                    <strong>{activeTeacherAlert?.telegram_sent ? "Đã gửi cảnh báo Telegram" :
                      activeTeacherAlert?.delivery_status === "FAILED" ? "Gửi cảnh báo chưa thành công" :
                      activeTeacherAlert?.delivery_status === "DISABLED" ? "Đã ghi nhận cảnh báo; Telegram chưa bật" : "Đã ghi nhận cảnh báo trên hệ thống"}</strong>
                    <p>{activeTeacherAlert?.hold_seconds ?? 0} giây mức cao được backend ghi nhận.</p>
                  </div>
                </div>
                {activeTeacherAlert && onAcknowledgeAlert && (
                  <button
                    type="button"
                    className="teacher-escalation-ack-btn"
                    disabled={acknowledging}
                    onClick={() => void handleAcknowledge()}
                  >
                    {acknowledging ? "Đang xác nhận..." : "Xác nhận đã hỗ trợ học sinh"}
                  </button>
                )}
              </div>
            ) : stressEval.tier === "HIGH" ? (
              <div className="teacher-escalation-stack">
                <div className="teacher-escalation-row">
                  <ShieldAlert size={16} aria-hidden="true" />
                  <div>
                    <strong>Mức cao · {inGrace?'Tạm mất tín hiệu':lifecycle?.version===3&&!trackerMatches?'Đang đồng bộ':`kiểm chứng ${Math.min(10,Math.floor(stressEval.highHoldSeconds))}/${stressEval.holdTargetSeconds}s`}</strong>
                    <p>{inGrace?'Chờ tín hiệu trở lại để xác nhận.':alertTracker?.confirmation_pending&&stressEval.highHoldSeconds>=10?'Chờ kết quả AI tiếp theo xác nhận.':'Hai kết quả AI mức cao cách nhau đủ 10s sẽ báo giáo viên.'}</p>
                  </div>
                </div>
                <div className="teacher-hold-bar" aria-hidden="true">
                  <span style={{ width: `${holdProgressPct}%` }} />
                </div>
              </div>
            ) : (
              <div className="teacher-escalation-row">
                <ShieldAlert size={16} aria-hidden="true" />
                <div>
                  <strong>Căng thẳng vừa · chỉ hiển thị Dashboard</strong>
                  <p>Chưa gửi cảnh báo về điện thoại giáo viên.</p>
                </div>
              </div>
            )}
          </div>
        )}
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
