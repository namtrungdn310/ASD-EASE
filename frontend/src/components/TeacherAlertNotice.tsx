import { formatProbability } from '../utils/probability';
import { BellRing, CheckCircle2, ShieldAlert } from 'lucide-react';
import type { TeacherAlertItem } from '../api/alerts';

interface Props {
  alert?: TeacherAlertItem | null;
  holdSeconds?: number;
  holdTargetSeconds?: number;
  waitingForAi?: boolean;
  signalLost?: boolean;
  synchronizing?: boolean;
  busy?: boolean;
  urgent?: boolean;
  className?: string;
  onAcknowledge?: () => void;
}

/** Same confirmation and acknowledgement controls on desktop and phone. */
export function TeacherAlertNotice({ alert, holdSeconds = 0, holdTargetSeconds = 10,
  waitingForAi = false, signalLost = false, synchronizing = false,
  busy = false, urgent = false, className = '', onAcknowledge }: Props) {
  const acknowledged = Boolean(alert?.acknowledged);
  const target = Math.max(1, holdTargetSeconds);
  const elapsed = Math.max(0, Math.min(target, holdSeconds));
  const heading = alert ? acknowledged ? 'Đã tiếp nhận hỗ trợ' : 'Đã ghi nhận cảnh báo' :
    signalLost ? 'Tạm mất tín hiệu' : synchronizing ? 'Đang đồng bộ' :
    waitingForAi ? 'Chờ AI xác nhận' : 'Mức cao';
  const Icon = alert ? acknowledged ? CheckCircle2 : BellRing : ShieldAlert;
  const peak = alert?.peak_probability ?? alert?.probability;
  const peakAt = alert?.peak_at ?? alert?.triggered_at;
  const peakDate = peakAt ? new Date(peakAt) : null;
  return <div className={`teacher-escalation-box ${className}`.trim()}
    data-tier={alert ? 'ALERTED' : 'HIGH'} data-acked={acknowledged}
    role={urgent && alert && !acknowledged ? 'alert' : 'status'}
    aria-live={urgent && alert && !acknowledged ? 'assertive' : 'polite'}>
    <div className="teacher-escalation-stack">
      <div className="teacher-escalation-row">
        <Icon size={16} aria-hidden="true" />
        <strong>{heading}</strong>
        {!alert && !synchronizing && <span className="teacher-hold-count">{`${Math.floor(elapsed)}/${target}s`}</span>}
      </div>
      {alert && peak != null && <div className="teacher-alert-peak">
        <span>Xác suất đỉnh <strong>{formatProbability(peak)}</strong></span>
        {peakDate && !Number.isNaN(peakDate.valueOf()) && <time dateTime={peakAt!}
          title={peakDate.toLocaleString('vi-VN')}>{peakDate.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })}</time>}
      </div>}
      {alert ? !acknowledged && onAcknowledge && <button type="button"
        className="teacher-escalation-ack-btn" disabled={busy} onClick={onAcknowledge}>
        {busy ? 'Đang xác nhận ...' : 'Xác nhận đã hỗ trợ'}
      </button> : <div className="teacher-hold-bar" role="progressbar" aria-label="Thời gian duy trì mức cao"
        aria-valuemin={0} aria-valuemax={target} aria-valuenow={elapsed}>
        <span style={{ width: `${Math.round(elapsed / target * 100)}%` }} />
      </div>}
    </div>
  </div>;
}
