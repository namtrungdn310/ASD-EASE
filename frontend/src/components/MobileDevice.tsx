import { formatProbability } from '../utils/probability';
import { useEffect, useRef } from 'react';
import { BrainCircuit } from 'lucide-react';
import type { DeviceAlertTrackerSnapshot } from '../api/alerts';
import type { TelemetryStream } from '../utils/telemetryStream';
import { heartRateDisplay } from '../utils/heartRateDisplay';
import { anchorCountdown, computeCountdown, type CountdownAnchor } from './PredictionPanel';
import { advancePredictionDuration, predictionDurationSeconds, type PredictionDurationAnchor } from '../utils/predictionDuration';
import { formatDuration } from '../utils/duration';
import { stressTierLabel } from '../utils/stressTier';
import { PanelTitle } from './PanelTitle';
import { PredictionStatus } from './PredictionStatus';

export function MobileDevice({ stream, live, nowMs, tracker, deviceId }: {
  stream: TelemetryStream | null; live: boolean; nowMs: number; tracker: DeviceAlertTrackerSnapshot | null; deviceId?: string | null;
}) {
  const current = live ? stream?.telemetry ?? null : null;
  const selectedDeviceId = deviceId ?? stream?.telemetry.device_id ?? tracker?.device_id;
  // Tên model là thông tin thiết bị, không hết hạn theo nhịp dữ liệu trực tiếp.
  // Khi gói mới ghi "none", không lấy tên model cũ từ tracker để thay thế.
  const modelVersion = stream && stream.telemetry.device_id === selectedDeviceId ? stream.telemetry.model_version
    : tracker?.device_id === selectedDeviceId ? tracker?.model_version : null;
  const points = stream?.points ?? [];
  const life = current?.inference?.lifecycle;
  const countdownAnchor = useRef<CountdownAnchor | null>(null);
  const durationAnchor = useRef<PredictionDurationAnchor | null>(null);
  const age = stream ? Math.max(0, nowMs - stream.receivedAtMs) : 0;
  const tier = tracker?.stress_tier ?? 'NONE';
  const model = Boolean(current && current.model_version !== 'none');
  const synced = live && tracker?.fresh !== false && tracker?.device_id === current?.device_id &&
    (life?.version !== 3 || tracker?.measurement_id === life.measurement_id);
  // Derive the new scope before painting. An old READY deadline must never
  // flash as a shorter countdown when firmware starts a new 60s warmup.
  const anchor = anchorCountdown(countdownAnchor.current, current, stream?.receivedAtMs);
  const durationState = advancePredictionDuration(durationAnchor.current, current, tier,
    Boolean(synced && model && (current?.prediction.state === 'NORMAL' || current?.prediction.state === 'ATTENTION')),
    life?.version === 3 && life.measurement_state === 'GRACE');
  useEffect(() => {
    countdownAnchor.current = anchor;
    durationAnchor.current = durationState;
  }, [anchor, durationState]);
  const remainingMs = life?.version === 3 ? life.measurement_state === 'GRACE' ? life.grace_remaining_ms : life.next_inference_ms : 0;
  const countdown = computeCountdown(current, points, Boolean(synced), model,
    anchor ? Math.max(0, remainingMs - Math.max(0, anchor.deadline - nowMs)) : age);
  const active = synced && model && countdown.graceCountdown == null &&
    (countdown.effectiveState === 'NORMAL' || countdown.effectiveState === 'ATTENTION');
  const inGrace = countdown.graceCountdown != null;
  // Firmware tạm dừng cửa sổ AI trong GRACE; chỉ bộ đếm chờ tín hiệu tiếp tục chạy.
  const nextSeconds = inGrace && life ? Math.ceil(life.next_inference_ms / 1000) : countdown.countdown;
  const timer = inGrace
    ? `${nextSeconds != null ? `${nextSeconds}s | ` : ''}${countdown.graceCountdown}s`
    : countdown.countdown != null ? `${countdown.countdown}s` : null;
  const hasState = synced && model && (countdown.effectiveState === 'NORMAL' || countdown.effectiveState === 'ATTENTION');
  const stateLabel = hasState ? stressTierLabel(tier) : synced && model && countdown.effectiveState === 'CALIBRATING' ? 'Đang hiệu chuẩn' : '—';
  const hr = heartRateDisplay(current, points, live);
  const vector = current && current.schema_version !== '1.0' ? current.movement : null;
  const display = (value: number | null | undefined, digits = 1) => value == null ? '—' : value.toFixed(digits);
  const duration = active ? predictionDurationSeconds(durationState, age) : null;
  return <>
    <section className="mobile-prediction" aria-labelledby="mobile-prediction-title" data-tier={hasState ? tier : 'NONE'}>
      <header><h2 id="mobile-prediction-title"><BrainCircuit size={18} aria-hidden="true" />Dự đoán AI</h2>
        <PredictionStatus active={Boolean(active || synced && model && countdown.effectiveState === 'CALIBRATING')} /></header>
      <dl>
        <div className="mobile-predicted-state"><dt>Trạng thái</dt><dd>
          <span>{stateLabel}</span>
          {timer && <span className="mobile-prediction-countdown" role="timer"
            aria-label={inGrace ? `Cửa sổ AI tạm dừng${nextSeconds != null ? `, còn ${nextSeconds} giây` : ''}; chờ tín hiệu ${countdown.graceCountdown} giây` : countdown.effectiveState === 'CALIBRATING' ? `Hiệu chuẩn còn ${countdown.countdown} giây` : `Dự đoán tiếp theo sau ${countdown.countdown} giây`}>({timer})</span>}
        </dd></div>
        <div><dt>Xác suất</dt><dd>{active && tracker?.probability != null ? formatProbability(tracker.probability) : '—'}</dd></div>
        <div><dt>Khoảng thời gian</dt><dd>{duration == null ? '—' : formatDuration(duration)}</dd></div>
      </dl>
      <p className="mobile-model-name">Mô hình: {modelVersion && modelVersion !== 'none' ? modelVersion : '—'}</p>
    </section>
    <div className="mobile-sensor-grid">
      <MobileMetric title="Nhịp tim" value={display(hr.value)} unit="bpm" held={hr.predicted} blue />
      <MobileMetric title="Điện da (GSR)" value={display(current?.gsr.raw, 0)} unit="ADC" blue />
      {(['acceleration', 'angular_velocity'] as const).map(kind => {
        const values = vector?.[kind];
        return <MobileMetric key={kind} title={kind === 'acceleration' ? 'Gia tốc' : 'Tốc độ xoay'}
          value={display(values ? Math.hypot(values.x, values.y, values.z) : null, 2)}
          unit={kind === 'acceleration' ? 'm/s²' : '°/s'} blue={kind === 'acceleration'} />;
      })}
    </div>
  </>;
}


function MobileMetric({ title, value, unit, held = false, blue = false }: {
  title: string; value: string; unit: string; held?: boolean; blue?: boolean;
}) {
  return <section className="sensor-panel" aria-label={`${title}, đơn vị ${unit}`}>
    <PanelTitle className="sensor-title">{title}</PanelTitle>
    <p className="sensor-value" data-missing={value === '—'} data-held={held} data-blue={blue}
      aria-label={held ? `${value} ${unit}, nhịp duy trì` : undefined}>
      <span>{value}</span><span className="sensor-unit"> {unit}</span>
    </p>
  </section>;
}
