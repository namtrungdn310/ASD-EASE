import { useRef } from 'react';
import { createPortal } from 'react-dom';
import { useDialogFocus } from '../hooks/useDialogFocus';
import { reportPeriodLabel, type ReportFilter } from '../utils/reportPeriod';

export interface ReportDeleteScope {
  deviceId: string;
  period: ReportFilter;
  count: number;
  cutoff: number;
  revision: string;
}

export function ReportDeleteDialog({ scope, busy, error, onClose, onConfirm }: {
  scope: ReportDeleteScope; busy: boolean; error: string;
  onClose: () => void; onConfirm: () => void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  const close = useRef(onClose); close.current = onClose;
  const stableClose = useRef(() => close.current()).current;
  useDialogFocus(dialog, stableClose, busy);
  const count = scope.count.toLocaleString('vi-VN');
  return createPortal(<div className="report-dialog-backdrop" onClick={event => {
    if (event.target === event.currentTarget && !busy) onClose();
  }}>
    <div ref={dialog} className="report-delete-dialog" role="dialog" aria-modal="true"
      aria-labelledby="report-delete-title" aria-describedby="report-delete-description" tabIndex={-1}>
      <h3 id="report-delete-title">{scope.period.kind === 'all' ? 'Xóa tất cả báo cáo?' : `Xóa báo cáo ${scope.period.kind === 'day' ? 'ngày' : 'tháng'} ${reportPeriodLabel(scope.period)}?`}</h3>
      <p id="report-delete-description">{count} bản ghi của <strong>{scope.deviceId}</strong> sẽ bị xóa.</p>
      <p className="report-delete-note">Dữ liệu cảm biến và dữ liệu gán nhãn được giữ lại.</p>
      {error && <p className="report-delete-error" role="alert">{error}</p>}
      <div className="report-dialog-actions">
        <button type="button" disabled={busy} onClick={onClose}>Hủy</button>
        <button type="button" className="report-confirm-delete" disabled={busy} onClick={onConfirm}>
          {busy ? 'Đang xóa ...' : `Xóa ${count} bản ghi`}
        </button>
      </div>
    </div>
  </div>, document.body);
}
