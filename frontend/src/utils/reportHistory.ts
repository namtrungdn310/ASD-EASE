import type { AiEvent, AiEventHistory } from "../api/reports";
import type { ChartPoint } from '../types/telemetry';
import { heartRatePlot, isHeartRateTracked } from './heartRateDisplay';

export function reportReason(event: Pick<AiEvent, "reason">): string {
  return event.reason?.trim() || "Chưa lưu lý do cảnh báo";
}

/** Same ten-second spacing as the model update; keep a partial final interval honest. */
export function reportWindowTicks(startMs: number, endMs: number): number[] {
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs < startMs) return [];
  const ticks: number[] = [];
  for (let at = startMs; at < endMs; at += 10000) ticks.push(at);
  return [...ticks, endMs];
}

export interface EventWindowPoint {
  time: number;
  hr: number | null;
  hrForecast?: number | null;
  gsr: number | null;
  ax: number | null;
  ay: number | null;
  az: number | null;
}

/** Chỉ dùng snapshot đã lưu; điểm null đánh dấu khoảng mất gói, không nội suy số đo. */
export function buildEventWindowData(history: AiEventHistory | null) {
  const points: EventWindowPoint[] = [];
  for (const item of history?.items ?? []) {
    const t = item.telemetry;
    const previous = points.at(-1);
    if (previous && t.timestamp_ms - previous.time > 2500) {
      points.push({ time: previous.time + 1, hr: null, gsr: null, ax: null, ay: null, az: null });
    }
    const acceleration = t.schema_version === "1.0" ? null : t.movement.acceleration;
    points.push({ time: t.timestamp_ms, hr: t.hr_bpm, gsr: t.gsr.raw,
                  ax: acceleration?.x ?? null, ay: acceleration?.y ?? null, az: acceleration?.z ?? null });
  }
  return { windowStartMs: history?.window_start_ms ?? 0, windowEndMs: history?.window_end_ms ?? 0, points };
}

/** Replays the Dashboard presentation only; saved HR and model inputs stay unchanged. */
export function buildEventHeartRateData(history: AiEventHistory | null): EventWindowPoint[] {
  const { points } = buildEventWindowData(history);
  const forecasts = new Map<number, number | null>();
  let segment: ChartPoint[] = [];
  let previousMeasurement: string | undefined;
  const flush = () => {
    for (const point of heartRatePlot(segment, true)) forecasts.set(point.time, point.hrForecast);
    segment = [];
  };
  for (const { telemetry: t } of history?.items ?? []) {
    const life = t.inference?.lifecycle;
    const measurement = life?.version === 3 ? life.measurement_id : undefined;
    const previous = segment.at(-1);
    if (!isHeartRateTracked(t) || previous &&
        (t.timestamp_ms / 1000 - previous.time > 2.5 || measurement !== previousMeasurement)) flush();
    previousMeasurement = measurement;
    if (!isHeartRateTracked(t)) continue;
    const noContact = (t.schema_version === '1.2' || t.schema_version === '1.3') &&
      t.signal_quality.hr.reason === 'no_contact';
    segment.push({ time: t.timestamp_ms / 1000, hr: t.hr_bpm, hrNoContact: noContact,
      ...(life?.version === 3 ? { measurementId: life.measurement_id, measurementState: life.measurement_state,
        ...(life.hr_measured_at_boot_ms !== null ? { hrMeasuredAtSeconds:
          (t.timestamp_ms - (life.observed_at_boot_ms - life.hr_measured_at_boot_ms)) / 1000 } : {}) } : {}),
      gsr: null, movement: null, ax: null, ay: null, az: null, gx: null, gy: null, gz: null, probability: null });
  }
  flush();
  return points.map(point => ({ ...point, hrForecast: forecasts.get(point.time / 1000) ?? null }));
}
