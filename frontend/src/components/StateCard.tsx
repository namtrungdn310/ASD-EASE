import type { EngineeringState } from "../types/telemetry";
import type { StressTier } from "../utils/stressTier";

const labels: Record<EngineeringState, string> = {
  NORMAL: "Bình thường",
  ATTENTION: "Cần theo dõi",
  UNCERTAIN: "Chưa xác định",
  CALIBRATING: "Đang hiệu chuẩn",
};

export function StateCard({
  state,
  stressTier,
  probability,
  period,
  countdown,
  graceCountdown,
  modelVersion,
  live = true,
  synthetic = false,
}: {
  state?: EngineeringState;
  stressTier?: StressTier;
  probability?: number | null;
  period?: string | null;
  countdown?: number | null;
  graceCountdown?: number | null;
  modelVersion?: string;
  live?: boolean;
  synthetic?: boolean;
}) {
  const available =
    live &&
    state !== undefined &&
    (synthetic || (modelVersion !== undefined && modelVersion !== "none"));
  const showTierBadge =
    available &&
    state === "ATTENTION" &&
    (stressTier === "MODERATE" || stressTier === "HIGH");

  return (
    <dl className="prediction-readings">
      <div>
        <dt>Trạng thái dự đoán</dt>
        <dd
          className="analysis-state"
          data-missing={!available}
          data-state={available ? state : undefined}
          data-tier={showTierBadge ? stressTier : undefined}
        >
          <strong>{available && state !== undefined ? labels[state] : "—"}</strong>
          {showTierBadge && (
            <span className="stress-tier-pill" data-tier={stressTier}>
              {stressTier === "HIGH" ? "Mức cao" : "Mức vừa"}
            </span>
          )}
          {available && (countdown != null || graceCountdown != null) && (
            <span className="analysis-countdown" title={graceCountdown != null ? "Chờ tín hiệu trở lại" : "Lần cập nhật tiếp theo"}>
              ({countdown != null ? `${countdown}s` : ""}
              {countdown != null && graceCountdown != null ? " | " : ""}
              {graceCountdown != null ? `${graceCountdown}s` : ""})
            </span>
          )}
        </dd>
      </div>
      <div>
        <dt>Khoảng thời gian</dt>
        <dd className="prediction-period" data-missing={!available || !period}>
          {available && period ? period : "—"}
        </dd>
      </div>
      <div>
        <dt>Xác suất</dt>
        <dd className="prediction-probability" data-missing={!available || probability == null}>
          {available && probability != null ? `${Math.round(probability * 100)}%` : "—"}
        </dd>
      </div>
    </dl>
  );
}
