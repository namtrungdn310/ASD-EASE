import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '../api';
import { fetchWithOperatorRetry } from '../api/alerts';
import { isTelemetry } from '../utils/parseTelemetry';
import type { Telemetry } from '../types/telemetry';
import { updateTelemetryStream, type TelemetryStream } from '../utils/telemetryStream';

export function useTeacherMetrics(deviceId: string | null, enabled: boolean, nowMs: number) {
  const [sample, setSample] = useState<{ deviceId: string; stream: TelemetryStream; received: number } | null>(null);
  useEffect(() => {
    setSample(null);
    if (!enabled || !deviceId) return;
    const controller = new AbortController();
    let timer: number | undefined;
    let polling = false;
    const poll = async () => {
      if (polling || controller.signal.aborted) return;
      polling = true;
      try {
        const url = new URL(`${getApiBaseUrl().replace(/\/$/, '')}/api/v1/teacher/telemetry`);
        url.searchParams.set('device_id', deviceId);
        const response = await fetchWithOperatorRetry(url, { method: 'GET' }, controller.signal);
        if (!response.ok) throw Error('not ready');
        const data = await response.json();
        if (!controller.signal.aborted && data.fresh === true && Number.isFinite(data.age_ms) && data.age_ms >= 0 && data.age_ms <= 5000 &&
            isTelemetry(data.telemetry) && data.telemetry.device_id === deviceId && data.telemetry.data_origin === 'DEVICE') {
          const received = performance.now() - data.age_ms;
          setSample(previous => ({ deviceId, received, stream: updateTelemetryStream(
            previous?.deviceId === deviceId ? previous.stream : null, data.telemetry as Telemetry, received) }));
        } else if (!controller.signal.aborted) setSample(null);
      } catch { /* Let the five-second lease expire; never substitute old data. */ }
      polling = false;
      if (!controller.signal.aborted) timer = window.setTimeout(poll, document.hidden ? 5000 : 500);
    };
    const resume = () => { if (!document.hidden) { window.clearTimeout(timer); void poll(); } };
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('online', resume);
    void poll();
    return () => { controller.abort(); window.clearTimeout(timer); document.removeEventListener('visibilitychange', resume); window.removeEventListener('online', resume); };
  }, [deviceId, enabled]);
  const stream = enabled && sample?.deviceId === deviceId ? sample.stream : null;
  const live = Boolean(stream && sample && nowMs - sample.received <= 5000);
  return { stream, live, telemetry: live ? stream!.telemetry : null, receivedAt: sample?.received ?? null };
}
