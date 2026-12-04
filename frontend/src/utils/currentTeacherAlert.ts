import type { AlertStatusResponse, TeacherAlertItem } from '../api/alerts';
import type { Telemetry } from '../types/telemetry';

/** Pending alerts remain in history; only this measurement can drive live UI/audio. */
export function currentTeacherAlert(
  alert: TeacherAlertItem | null | undefined,
  telemetry: Telemetry | null,
  live: boolean,
  selectedDeviceId: string | null | undefined = telemetry?.device_id,
): TeacherAlertItem | null {
  if (!live || !alert || !telemetry || telemetry.data_origin !== 'DEVICE' ||
      telemetry.model_version === 'none' || alert.source !== 'LIVE_AI' ||
      telemetry.device_id !== selectedDeviceId || alert.device_id !== selectedDeviceId ||
      alert.session_id !== telemetry.session_id ||
      !['NORMAL', 'ATTENTION'].includes(telemetry.prediction.state)) return null;

  const life = telemetry.inference?.lifecycle;
  if (life?.version === 3 && (
      !['READY', 'GRACE'].includes(life.measurement_state) ||
      alert.measurement_id !== life.measurement_id ||
      alert.model_version !== telemetry.model_version ||
      alert.feature_version !== telemetry.inference?.feature_version ||
      alert.policy_version !== telemetry.inference?.policy_version)) return null;
  return alert;
}

/** A recorded request for support survives the measurement; it cannot drive live AI/audio. */
export function pendingTeacherAlert(snapshot: AlertStatusResponse | null, deviceId: string | null): TeacherAlertItem | null {
  if (!snapshot || !deviceId) return null;
  const eligible = (item: TeacherAlertItem | null | undefined): item is TeacherAlertItem =>
    Boolean(item && item.device_id === deviceId && item.source === 'LIVE_AI' && !item.acknowledged);
  if (snapshot.pending_alert !== undefined) return eligible(snapshot.pending_alert) ? snapshot.pending_alert : null;
  // Compatibility while the backend and PWA are updating to the same version.
  return [snapshot.tracker?.active_alert, ...snapshot.recent_alerts].filter(eligible)
    .sort((a, b) => (b.triggered_at ?? '').localeCompare(a.triggered_at ?? ''))[0] ?? null;
}
