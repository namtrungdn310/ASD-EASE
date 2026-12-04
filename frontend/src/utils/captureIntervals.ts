import type { CaptureContext, CaptureSamplePayload, LabelInterval } from '../api/datasetCapture';

export type CaptureLabel = 0 | 1;
export type SlotLabels = Array<CaptureLabel | null>;
export type LabelContexts = Record<CaptureLabel, CaptureContext | ''>;
export interface CaptureSlot { startMs: number; endMs: number; startSeconds: number; endSeconds: number }

/** Display ten-second rows; the final exclusive bound includes the last real sample. */
export function captureSlots(samples: CaptureSamplePayload[]): CaptureSlot[] {
  if (!samples.length) return [];
  const first = samples[0].timestamp_ms, last = samples.at(-1)!.timestamp_ms;
  const span = last - first;
  const count = Math.max(1, Math.ceil(span / 10000));
  return Array.from({ length: count }, (_, index) => {
    const end = index === count - 1 ? span + 1 : (index + 1) * 10000;
    return { startMs: first + index * 10000, endMs: first + end,
      startSeconds: index * 10, endSeconds: Math.ceil((index === count - 1 ? span : end) / 1000) };
  });
}

/** Adjacent equal labels form one annotation, preserving complete 60-second training windows. */
export function captureLabelIntervals(slots: CaptureSlot[], labels: SlotLabels, contexts: LabelContexts): LabelInterval[] {
  const result: LabelInterval[] = [];
  slots.forEach((slot, index) => {
    const label = labels[index];
    if (label == null) return;
    const context = contexts[label];
    if (!context) throw new Error(label === 0 ? 'Chọn ngữ cảnh cho No stress.' : 'Chọn ngữ cảnh cho Stress.');
    const previous = result.at(-1);
    if (previous?.end_ms === slot.startMs && previous.label === label && previous.context === context) {
      previous.end_ms = slot.endMs;
    } else result.push({ start_ms: slot.startMs, end_ms: slot.endMs, label, context });
  });
  return result;
}
