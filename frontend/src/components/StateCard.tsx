import { formatProbability } from '../utils/probability';
import type { EngineeringState } from "../types/telemetry";
import type { StressTier } from "../utils/stressTier";
import { stressTierLabel } from "../utils/stressTier";
import { formatDuration } from '../utils/duration';

const labels: Record<EngineeringState, string> = {
  NORMAL: "Bình thường",
  ATTENTION: "Căng thẳng",
  UNCERTAIN: "Chưa xác định",
  CALIBRATING: "Đang hiệu chuẩn",
};

export function StateCard({
  state,
  stressTier,
  probability,
  durationSeconds,
  countdown,
  graceCountdown,
  modelVersion,
  live = true,
  synthetic = false,
}: {
  state?: EngineeringState;
  stressTier?: StressTier;
  probability?: number | null;
  durationSeconds?: number | null;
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
  const hasStressTier =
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
          data-tier={hasStressTier ? stressTier : undefined}
          data-grace={available && graceCountdown != null}
        >
          <strong>{available && state !== undefined ? hasStressTier && stressTier ? stressTierLabel(stressTier) : labels[state] : "—"}</strong>
          {available && graceCountdown != null ? (
            <span className="analysis-countdown analysis-grace-countdown" role="timer" aria-label="Thời gian chờ tín hiệu trở lại">
              Chờ tín hiệu: {graceCountdown}s
            </span>
          ) : available && countdown != null ? (
            <span className="analysis-countdown" role="timer"
              aria-label={state === 'CALIBRATING' ? `Hiệu chuẩn còn ${countdown} giây` : `Dự đoán tiếp theo sau ${countdown} giây`}
              title={state === 'CALIBRATING' ? 'Thời gian hiệu chuẩn còn lại' : 'Dự đoán AI tiếp theo'}>({countdown}s)</span>
          ) : null}
        </dd>
      </div>
      <div>
        <dt>Khoảng thời gian</dt>
        <dd className="prediction-period" data-missing={!available || durationSeconds==null}
          title="Thời gian duy trì trạng thái cảnh báo hiện tại">
          {available && durationSeconds!=null ? formatDuration(durationSeconds) : "—"}
        </dd>
      </div>
      <div>
        <dt>Xác suất</dt>
        <dd className="prediction-probability" data-missing={!available || probability == null}>
          {available && probability != null ? formatProbability(probability) : "—"}
        </dd>
      </div>
    </dl>
  );
}
