import type { ChartPoint, EngineeringState, Telemetry } from "../types/telemetry";

export type StressTier = "NONE" | "MODERATE" | "HIGH";

export const MODERATE_ENTER_THRESHOLD = 0.80;
export const HIGH_ENTER_THRESHOLD = 0.90;
export const HIGH_EXIT_TO_MODERATE_MAX = 0.85;
export const NORMAL_EXIT_MAX = 0.65;
export const HIGH_ALERT_HOLD_SECONDS = 10;

/**
 * Máy trạng thái 3 mức căng thẳng có trễ (Hysteresis) đồng nhất AI - Backend - Frontend:
 * - NORMAL (NONE): <80% giữ NONE | 80%..89.9% -> MODERATE | >=90% -> HIGH
 * - MODERATE (Mức vừa): <=65% -> NONE | 65.1%..89.9% giữ MODERATE | >=90% -> HIGH
 * - HIGH (Mức cao): <=65% -> NONE | 65.1%..85% -> MODERATE | >85% giữ HIGH
 */
export function evaluateStressTierTransition(
  prevTier: StressTier,
  state: EngineeringState | undefined,
  probability: number | null | undefined
): StressTier {
  if (state !== "NORMAL" && state !== "ATTENTION") {
    return "NONE";
  }
  if (probability == null || !Number.isFinite(probability)) {
    return state === "ATTENTION" ? "MODERATE" : "NONE";
  }
  switch (prevTier) {
    case "NONE":
      if (probability >= HIGH_ENTER_THRESHOLD) return "HIGH";
      if (probability >= MODERATE_ENTER_THRESHOLD) return "MODERATE";
      return "NONE";
    case "MODERATE":
      if (probability >= HIGH_ENTER_THRESHOLD) return "HIGH";
      if (probability <= NORMAL_EXIT_MAX) return "NONE";
      return "MODERATE";
    case "HIGH":
      if (probability <= NORMAL_EXIT_MAX) return "NONE";
      if (probability <= HIGH_EXIT_TO_MODERATE_MAX) return "MODERATE";
      return "HIGH";
  }
}

export interface LiveStressEvaluation {
  tier: StressTier;
  highHoldSeconds: number;
  holdTargetSeconds: number;
  escalatedToTeacher: boolean;
}

export function computeLiveStressEvaluation(
  telemetry: Telemetry | null,
  points: ChartPoint[] | undefined,
  live: boolean,
  activeModel: boolean,
  effectiveState?: EngineeringState
): LiveStressEvaluation {
  const empty: LiveStressEvaluation = {
    tier: "NONE",
    highHoldSeconds: 0,
    holdTargetSeconds: HIGH_ALERT_HOLD_SECONDS,
    escalatedToTeacher: false,
  };
  if (!live || !activeModel || !telemetry) {
    return empty;
  }
  const resolvedState = effectiveState ?? telemetry.prediction.state;
  if (resolvedState !== "NORMAL" && resolvedState !== "ATTENTION") {
    return empty;
  }
  if(telemetry.inference?.lifecycle){
    // Tier is firmware policy output; the backend owns durable alert hold/dispatch.
    return {...empty,tier:telemetry.inference.lifecycle.tier};
  }

  let tier: StressTier = "NONE";
  let highSinceSec: number | null = null;
  let lastSeenSec: number | null = null;

  if (points && points.length > 0) {
    for (const point of points) {
      if (point.calibValidSeconds !== undefined || point.predictionState === "UNCERTAIN") {
        tier = "NONE";
        highSinceSec = null;
        lastSeenSec = point.time;
        continue;
      }
      if (point.hrNoContact || (point.noContactSeconds && point.noContactSeconds > 0)) {
        // Trong 5s ân hạn hở tay: giữ nguyên bậc nhưng không cộng thêm giây giữ mức CAO
        lastSeenSec = point.time;
        continue;
      }
      const pState: EngineeringState | undefined =
        point.predictionState ??
        (point.probability != null
          ? point.probability >= MODERATE_ENTER_THRESHOLD
            ? "ATTENTION"
            : "NORMAL"
          : undefined);
      const nextTier = evaluateStressTierTransition(tier, pState, point.probability);
      if (nextTier !== "HIGH") {
        tier = nextTier;
        highSinceSec = null;
      } else {
        if (tier !== "HIGH" || highSinceSec === null) {
          highSinceSec = point.time;
        }
        tier = "HIGH";
      }
      lastSeenSec = point.time;
    }
  }

  const telSec = telemetry.timestamp_ms / 1000;
  if (lastSeenSec === null || telSec > lastSeenSec + 0.05) {
    const nextTier = evaluateStressTierTransition(tier, resolvedState, telemetry.prediction.probability);
    if (nextTier !== "HIGH") {
      tier = nextTier;
      highSinceSec = null;
    } else {
      if (tier !== "HIGH" || highSinceSec === null) {
        highSinceSec = telSec;
      }
      tier = "HIGH";
    }
    lastSeenSec = telSec;
  } else if (resolvedState === "NORMAL" && telemetry.prediction.probability != null && telemetry.prediction.probability <= NORMAL_EXIT_MAX) {
    tier = "NONE";
    highSinceSec = null;
  }

  const endSec = lastSeenSec ?? telSec;
  const highHoldSeconds =
    tier === "HIGH" && highSinceSec !== null && Number.isFinite(endSec - highSinceSec)
      ? Math.max(0, Math.floor(endSec - highSinceSec + 1e-6))
      : 0;

  return {
    tier,
    highHoldSeconds,
    holdTargetSeconds: HIGH_ALERT_HOLD_SECONDS,
    escalatedToTeacher: tier === "HIGH" && highHoldSeconds >= HIGH_ALERT_HOLD_SECONDS,
  };
}

export function stressTierLabel(tier: StressTier): string {
  if (tier === "HIGH") return "Cần theo dõi";
  if (tier === "MODERATE") return "Căng thẳng vừa";
  return "Bình thường";
}
