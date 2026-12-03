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
  recent_alerts: TeacherAlertItem[];
  telegram: TelegramConfigStatus;
}

export interface TeacherAccessPinInfo {
  lanHost: string | null;
  teacherUrl: string;
  pairUrl: string;
  pin: string;
  expiresInSeconds: number;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

async function fetchWithOperatorRetry(url: URL, init: RequestInit, signal?: AbortSignal): Promise<Response> {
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

export async function snoozeTeacherAlert(deviceId: string, minutes = 3): Promise<void> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/alerts/snooze`);
  const response = await fetchWithOperatorRetry(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_id: deviceId, minutes }),
  });
  if (!response.ok) throw new Error("SNOOZE_FAILED");
}

export async function triggerTestTeacherAlert(deviceId: string, signal?: AbortSignal): Promise<{
  alert: TeacherAlertItem;
  telegram: TelegramConfigStatus;
}> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/alerts/test`);
  const response = await fetchWithOperatorRetry(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_id: deviceId }),
  }, signal);
  if (!response.ok) throw new Error("TEST_ALERT_FAILED");
  return (await response.json()) as { alert: TeacherAlertItem; telegram: TelegramConfigStatus };
}

export async function saveTelegramAlertConfig(payload: {
  bot_token?: string;
  chat_id?: string;
  enabled: boolean;
}, signal?: AbortSignal): Promise<TelegramConfigStatus> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/alerts/telegram`);
  const response = await fetchWithOperatorRetry(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }, signal);
  if (!response.ok) throw new Error("TELEGRAM_SAVE_FAILED");
  const data = (await response.json()) as { telegram: TelegramConfigStatus };
  return data.telegram;
}

export async function requestTeacherAccessPin(_rotate = false, deviceId: string | null = null, signal?: AbortSignal): Promise<TeacherAccessPinInfo> {
  if (!deviceId) throw new Error("Chọn thiết bị trước khi ghép giáo viên.");
  const url = new URL(`${getApiBaseUrl().replace(/\/$/, "")}/api/v1/auth/teacher/pairing`);
  const response = await fetchWithOperatorRetry(url, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device_ids: [deviceId] }) }, signal);
  if (!response.ok) throw new Error("TEACHER_ACCESS_UNAVAILABLE");
  const data = await response.json();
  const origin = new URL(import.meta.env.VITE_PUBLIC_ORIGIN || window.location.origin);
  if (isLoopbackHostname(origin.hostname) && import.meta.env.VITE_LAN_HOST) origin.hostname = import.meta.env.VITE_LAN_HOST;
  return { lanHost: origin.hostname, teacherUrl: `${origin.origin}/#teacher?pair=${data.pair_id}`,
    pairUrl: `${origin.origin}/#teacher?pair=${data.pair_id}&pin=${data.pin}`, pin: data.pin, expiresInSeconds: data.expires_in_seconds };
}

export async function pairTeacherPhoneSession(pin: string): Promise<void> {
  const hash = typeof window === "undefined" ? "" : window.location.hash;
  const pair_id = new URLSearchParams(hash.slice(hash.indexOf("?") + 1)).get("pair");
  if (!pair_id) throw new Error("Mở liên kết ghép nối mới từ laptop rồi nhập PIN.");
  const response = await fetch(new URL(`${getApiBaseUrl().replace(/\/$/, "")}/api/v1/auth/teacher/login`), {
    method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pair_id, pin: pin.trim() }),
  });
  if (!response.ok) throw new Error("PIN sai, đã dùng hoặc hết hạn. Tạo liên kết mới trên laptop.");
}

export async function listTeacherDevices(signal?: AbortSignal): Promise<{device_id: string}[]> {
  const response = await fetch(new URL(`${getApiBaseUrl().replace(/\/$/, "")}/api/v1/auth/teacher/me`), { credentials: "include", cache: "no-store", signal });
  if (!response.ok) throw new Error("UNAUTHORIZED");
  const data = await response.json();
  return data.device_ids.map((device_id: string) => ({ device_id }));
}
