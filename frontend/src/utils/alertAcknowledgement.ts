import type { AlertStatusResponse, TeacherAlertItem } from '../api/alerts';

/** Paint the durable ACK immediately, keeping a newer peak already on screen. */
export function withAcknowledgedAlert(snapshot: AlertStatusResponse | null, confirmed: TeacherAlertItem): AlertStatusResponse | null {
  if (!snapshot || !confirmed.acknowledged) return snapshot;
  const merge = (item: TeacherAlertItem) => item.alert_id !== confirmed.alert_id ? item : {
    ...item, acknowledged: true, acknowledged_at: confirmed.acknowledged_at,
    acknowledged_by: confirmed.acknowledged_by, note: confirmed.note,
  };
  const tracker = snapshot.tracker;
  return { ...snapshot,
    pending_alert: snapshot.pending_alert ? merge(snapshot.pending_alert) : snapshot.pending_alert,
    tracker: tracker ? { ...tracker, active_alert: tracker.active_alert ? merge(tracker.active_alert) : null } : tracker,
    recent_alerts: snapshot.recent_alerts.map(merge),
  };
}
