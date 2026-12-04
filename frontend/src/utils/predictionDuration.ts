import type { Telemetry } from '../types/telemetry';
import type { StressTier } from './stressTier';

export interface PredictionDurationAnchor {
  scope: string;
  tier: StressTier;
  deviceTimeMs: number;
  elapsedMs: number;
  paused: boolean;
}

/** Duration of the displayed alert tier, independent of the model's 60s window. */
export function advancePredictionDuration(
  previous: PredictionDurationAnchor | null,
  telemetry: Telemetry | null,
  tier: StressTier,
  enabled: boolean,
  paused: boolean,
): PredictionDurationAnchor | null {
  if (!enabled || !telemetry || tier === 'NONE') return null;
  const life = telemetry.inference?.lifecycle;
  const deviceTimeMs = life?.observed_at_boot_ms ?? telemetry.timestamp_ms;
  if (!Number.isFinite(deviceTimeMs)) return null;
  const scope = JSON.stringify([telemetry.device_id, telemetry.session_id, telemetry.data_origin,
    telemetry.firmware_version, telemetry.model_version, telemetry.inference?.feature_version,
    telemetry.inference?.policy_version, life?.version === 3 ? life.measurement_id : null]);
  const delta = previous ? deviceTimeMs - previous.deviceTimeMs : 0;
  if (!previous || previous.scope !== scope || previous.tier !== tier || delta < 0 || delta > 5000) {
    return { scope, tier, deviceTimeMs, elapsedMs: 0, paused };
  }
  return { ...previous, deviceTimeMs, paused,
    elapsedMs: previous.elapsedMs + (!paused && !previous.paused ? delta : 0) };
}

export function predictionDurationSeconds(anchor: PredictionDurationAnchor | null, sincePacketMs = 0): number | null {
  if (!anchor) return null;
  const extension = !anchor.paused && Number.isFinite(sincePacketMs) ? Math.min(5000, Math.max(0, sincePacketMs)) : 0;
  return 1 + Math.floor((anchor.elapsedMs + extension) / 1000);
}
