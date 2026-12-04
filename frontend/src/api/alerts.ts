import { getApiBaseUrl, isLoopbackHostname } from "./index";
import { openLocalSession } from "../utils/localSession";
import type { StressTier } from "../utils/stressTier";

export interface TeacherAlertItem {
  model_version?: string|null;
  feature_version?: string|null;
  policy_version?: string|null;
  measurement_id?:string|null;
  boot_id?:string|null;
  alert_id: string;
  device_id: string;
  session_id: string | null;
  source: "LIVE_AI" | "TEST";
  triggered_at: string;
  timestamp_ms: number;
  probability: number;
  peak_probability?: number | null;
  peak_at?: string | null;
  peak_timestamp_ms?: number | null;
  hold_seconds: number;
  hr_bpm: number | null;
  gsr_raw: number | null;
  movement_level: string | null;
  current_tier: StressTier;
  student_calmed: boolean;
  acknowledged: boolean;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  note: string | null;
  telegram_sent: boolean;
  delivery_status?: "CREATED" | "QUEUED" | "SENDING" | "SENT" | "FAILED" | "DISABLED" | "UNKNOWN";
}

export interface DeviceAlertTrackerSnapshot {
  model_version?: string|null;
  feature_version?: string|null;
  policy_version?: string|null;
  measurement_id?: string|null;
  last_inference_sequence?: number;
  confirmed_high_results?: number;
  confirmation_pending?: boolean;
  last_seen_epoch?: number|null;
  fresh?: boolean;
  device_id: string;
  state: string;
  stress_tier: StressTier;
  probability: number | null;
  high_hold_ms: number;
  high_hold_seconds: number;
  hold_threshold_ms: number;
  hold_threshold_seconds: number;
  cooldown_seconds: number;
  snooze_remaining_seconds: number;
  hr_bpm: number | null;
  gsr_raw: number | null;
  movement_level: string | null;
  session_id: string | null;
  last_timestamp_ms: number | null;
  updated_at: string | null;
  active_alert: TeacherAlertItem | null;
}

export interface TelegramConfigStatus {
  configured: boolean;
  enabled: boolean;
  chat_id: string;
  masked_token: string;
}

export interface AlertStatusResponse {
  tracker?: DeviceAlertTrackerSnapshot;
  trackers?: DeviceAlertTrackerSnapshot[];
  pending_alert?: TeacherAlertItem | null;
  recent_alerts: TeacherAlertItem[];
  telegram: TelegramConfigStatus;
}

export interface TeacherAccessPinInfo {
  pairId: string;
  expiresAtMs: number;
  lanHost: string | null;
  teacherUrl: string;
  pairUrl: string;
  pin: string;
  expiresInSeconds: number;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export async function fetchWithOperatorRetry(url: URL, init: RequestInit, signal?: AbortSignal): Promise<Response> {
  const bounded = signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000);
  const send = () => fetch(url, { ...init, credentials: "include", cache: "no-store", signal: bounded });
  let response = await send();
  if (
    response.status === 401 &&
    import.meta.env.DEV &&
    typeof window !== "undefined" &&
    isLoopbackHostname(window.location.hostname) && !window.location.hash.startsWith("#teacher")
  ) {
    await openLocalSession(bounded);
    response = await send();
  }
  return response;
}

export async function fetchAlertStatus(
  deviceId: string | null,
  signal?: AbortSignal
): Promise<AlertStatusResponse | null> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/alerts/status`);
  if (deviceId) {
    url.searchParams.set("device_id", deviceId);
  }
  const response = await fetchWithOperatorRetry(url, { method: "GET" }, signal);
  if (response.status === 401) {
    throw new Error("UNAUTHORIZED");
  }
  if (!response.ok) return null;
  const data: unknown = await response.json();
  if (!isObject(data) || !Array.isArray(data.recent_alerts) || !isObject(data.telegram)) {
    return null;
  }
  return data as unknown as AlertStatusResponse;
}

export async function acknowledgeTeacherAlert(
  alertId: string,
  acknowledgedBy = "Giáo viên",
  note?: string
): Promise<TeacherAlertItem> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/alerts/${encodeURIComponent(alertId)}/acknowledge`);
  const response = await fetchWithOperatorRetry(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ acknowledged_by: acknowledgedBy, note: note ?? null }),
  });
  if (!response.ok) throw new Error("ACK_FAILED");
  const data = (await response.json()) as { alert: TeacherAlertItem };
  return data.alert;
}

export async function requestTeacherAccessPin(deviceId: string | null, signal?: AbortSignal, previousPairId?: string): Promise<TeacherAccessPinInfo> {
  if (!deviceId) throw new Error("Chọn thiết bị trước khi ghép giáo viên.");
  const url = new URL(`${getApiBaseUrl().replace(/\/$/, "")}/api/v1/auth/teacher/pairing`);
  const requestedAt = Date.now();
  const response = await fetchWithOperatorRetry(url, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_ids: [deviceId], ...(previousPairId ? { previous_pair_id: previousPairId } : {}) }) }, signal);
  if (!response.ok) throw new Error("TEACHER_ACCESS_UNAVAILABLE");
  const data = await response.json();
  if (typeof data.pair_id !== 'string' || typeof data.pin !== 'string' ||
      !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(data.pair_id) || !/^\d{6}$/.test(data.pin) ||
      typeof data.expires_in_seconds !== 'number' || !Number.isFinite(data.expires_in_seconds) ||
      data.expires_in_seconds <= 0 || data.expires_in_seconds > 300) throw Error('PAIR_RESPONSE_INVALID');
  const origin = new URL(data.public_origin || import.meta.env.VITE_PUBLIC_ORIGIN || window.location.origin);
  if (!data.public_origin && isLoopbackHostname(origin.hostname) && import.meta.env.VITE_LAN_HOST) origin.hostname = import.meta.env.VITE_LAN_HOST;
  return { pairId: data.pair_id, expiresAtMs: requestedAt + data.expires_in_seconds * 1000,
    lanHost: origin.hostname, teacherUrl: `${origin.origin}/#teacher?pair=${data.pair_id}`,
    pairUrl: `${origin.origin}/#teacher?pair=${data.pair_id}&pin=${data.pin}`, pin: data.pin, expiresInSeconds: data.expires_in_seconds };
}

export async function getTeacherPairingStatus(pairId: string, signal?: AbortSignal): Promise<'available' | 'used' | 'expired' | 'locked' | 'replaced'> {
  const url = new URL(`${getApiBaseUrl().replace(/\/$/, '')}/api/v1/auth/teacher/pairing/${encodeURIComponent(pairId)}`);
  const response = await fetchWithOperatorRetry(url, { method: 'GET' }, signal);
  if (response.status === 404) {
    const error = await response.json();
    if (error.detail === 'PAIR_NOT_FOUND') return 'expired';
    throw Error('PAIR_STATUS_UNAVAILABLE');
  }
  if (!response.ok) throw Error('PAIR_STATUS_UNAVAILABLE');
  const data = await response.json();
  if (!['available', 'used', 'expired', 'locked', 'replaced'].includes(data.state)) throw Error('PAIR_STATUS_INVALID');
  return data.state;
}

const pendingPairings = new Map<string, Promise<void>>();

export function parseTeacherPairingLink(value: string): { pairId: string; pin: string | null } {
  let url: URL;
  try { url = new URL(value); } catch { throw Error('Dán liên kết ghép nối từ laptop này.'); }
  const params = new URLSearchParams(url.hash.split('?')[1] || '');
  const pairId = params.get('pair') || '';
  if (url.origin !== window.location.origin || !url.hash.startsWith('#teacher?') || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(pairId)) {
    throw Error('Liên kết phải thuộc laptop và địa chỉ HTTPS đang mở.');
  }
  const pin = params.get('pin');
  return { pairId, pin: pin && /^\d{6}$/.test(pin) ? pin : null };
}

export async function pairTeacherPhoneSession(pin: string, pairingId?: string): Promise<void> {
  const hash = typeof window === "undefined" ? "" : window.location.hash;
  const pair_id = pairingId || new URLSearchParams(hash.slice(hash.indexOf("?") + 1)).get("pair");
  if (!pair_id) throw new Error("Mở liên kết ghép nối mới từ laptop rồi nhập PIN.");
  const key = `${pair_id}:${pin.trim()}`;
  if (pendingPairings.has(key)) return pendingPairings.get(key)!;
  const work = (async () => {
  const response = await fetch(new URL(`${getApiBaseUrl().replace(/\/$/, "")}/api/v1/auth/teacher/login`), {
    method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
    cache: 'no-store', signal: AbortSignal.timeout(10000),
    body: JSON.stringify({ pair_id, pin: pin.trim() }),
  });
  if (!response.ok) throw new Error("PIN sai, đã dùng hoặc hết hạn. Tạo liên kết mới trên laptop.");
  })();
  pendingPairings.set(key, work);
  try { await work; } finally { pendingPairings.delete(key); }
}

export async function listTeacherDevices(signal?: AbortSignal): Promise<{device_id: string}[]> {
  const response = await fetchWithOperatorRetry(new URL(`${getApiBaseUrl().replace(/\/$/, "")}/api/v1/auth/teacher/me`), { method: 'GET' }, signal);
  if (!response.ok) throw new Error("UNAUTHORIZED");
  const data = await response.json();
  return data.device_ids.map((device_id: string) => ({ device_id }));
}

export async function logoutTeacherPhone(): Promise<void> {
  const response = await fetchWithOperatorRetry(new URL(`${getApiBaseUrl().replace(/\/$/, '')}/api/v1/auth/teacher/logout`), { method: 'POST' });
  if (!response.ok) throw Error('LOGOUT_FAILED');
}
