import type { AiEvent, AiEventHistory } from "../api/reports";

export function reportReason(event: Pick<AiEvent, "reason">): string {
  return event.reason?.trim() || "—";
}

export interface EventWindowPoint {
  time: number;
  hr: number | null;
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
