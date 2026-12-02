import { getApiBaseUrl, isLoopbackHostname } from "./index";
import { openLocalSession } from "../utils/localSession";
import { isTelemetry } from "../utils/parseTelemetry";
import type { Telemetry } from "../types/telemetry";

export interface AiEvent {
  tier?: 'NONE'|'MODERATE'|'HIGH'|null;
  measurement_id?: string|null;
  policy_version?: string|null;
  id: number;
  device_id: string;
  session_id: string | null;
  state: "ATTENTION";
  probability: number;
  timestamp_ms: number;
  created_at: string;
  ended_at: string;
  record_count: number;
  reason: string | null;
  last_event_id: number;
  boot_id: string | null;
  data_origin: "DEVICE" | "SYNTHETIC" | "UNKNOWN";
  firmware_version: string | null;
  model_version: string | null;
  schema_version: string | null;
  end_timestamp_ms: number;
  duration_ms: number;
  time_basis: "backend_received_at";
  inference_count: number | null;
  history_available: boolean;
}

export interface AiEventHistory {
  measurement_id?:string|null;
  event_id: number;
  device_id: string;
  session_id: string | null;
  boot_id: string | null;
  data_origin: AiEvent["data_origin"];
  firmware_version: string | null;
  model_version: string | null;
  window_start_ms: number;
  window_end_ms: number;
  window_kind: "observation_context" | "model_snapshot_1hz";
  model_window_known: boolean;
  inference_metadata?: NonNullable<Telemetry['inference']>;
  status: "available" | "unavailable";
  truncated: boolean;
  items: { id: number; received_at: string; telemetry: Telemetry }[];
}

export interface AiReportPage { items: AiEvent[]; total: number; page: number; page_size: number }

export function eventTime(value: string): number {
  // SQLite có thể trả UTC không kèm hậu tố múi giờ.
  return Date.parse(/[zZ]$|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
}

export async function listAiReportPage(deviceId: string, page: number, signal: AbortSignal): Promise<AiReportPage> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/reports/ai`);
  url.searchParams.set("device_id", deviceId);
  url.searchParams.set("page", String(page));
  url.searchParams.set("page_size", "10");
  const send = () => fetch(url, { credentials: "include", cache: "no-store", signal });
  let response = await send();
  if (response.status === 401 && import.meta.env.DEV && typeof window !== "undefined" && isLoopbackHostname(window.location.hostname)) {
    await openLocalSession(signal ?? new AbortController().signal);
    response = await send();
  }
  if (!response.ok) throw new Error("Không tải được báo cáo. Kiểm tra kết nối backend.");
  const data: unknown = await response.json();
  if (data === null || typeof data !== "object" || !("items" in data) || !Array.isArray(data.items) ||
      !("total" in data) || !Number.isSafeInteger(data.total) || Number(data.total) < 0 ||
      !("page" in data) || data.page !== page || !("page_size" in data) || data.page_size !== 10) {
    throw new Error("Dữ liệu báo cáo không hợp lệ.");
  }
  const items = data.items.filter((item): item is AiEvent => item !== null && typeof item === "object" &&
    (item.tier===undefined||[null,'NONE','MODERATE','HIGH'].includes(item.tier)) &&
    (item.measurement_id==null||typeof item.measurement_id==='string') &&
    Number.isInteger(item.id) && item.device_id === deviceId && item.state === "ATTENTION" &&
    (item.session_id === null || typeof item.session_id === "string") &&
    typeof item.probability === "number" && Number.isFinite(item.probability) && item.probability >= 0 && item.probability <= 1 &&
    Number.isSafeInteger(item.timestamp_ms) && item.timestamp_ms >= 0 &&
    typeof item.created_at === "string" && Number.isFinite(eventTime(item.created_at)) &&
    typeof item.ended_at === "string" && Number.isFinite(eventTime(item.ended_at)) &&
    Number.isSafeInteger(item.record_count) && item.record_count > 0 &&
    (item.reason === null || typeof item.reason === "string") &&
    Number.isSafeInteger(item.last_event_id) && item.last_event_id > 0 &&
    (item.boot_id === null || typeof item.boot_id === "string") &&
    ["DEVICE", "SYNTHETIC", "UNKNOWN"].includes(item.data_origin) &&
    [item.firmware_version, item.model_version, item.schema_version].every(v => v === null || typeof v === "string") &&
    Number.isSafeInteger(item.end_timestamp_ms) && item.end_timestamp_ms >= item.timestamp_ms &&
    item.duration_ms === item.end_timestamp_ms - item.timestamp_ms &&
    item.time_basis === "backend_received_at" && (item.inference_count === null ||
      (Number.isSafeInteger(item.inference_count) && item.inference_count >= 0 && item.inference_count <= item.record_count)) &&
    typeof item.history_available === "boolean");
  return { items, total: Number(data.total), page, page_size: 10 };
}

export async function getAiEventHistory(event: AiEvent, signal: AbortSignal): Promise<AiEventHistory> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/reports/ai/${event.last_event_id}/history`);
  url.searchParams.set("device_id", event.device_id);
  const send = () => fetch(url, { credentials: "include", cache: "no-store", signal });
  let response = await send();
  if (response.status === 401 && import.meta.env.DEV && typeof window !== "undefined" && isLoopbackHostname(window.location.hostname)) {
    await openLocalSession(signal);
    response = await send();
  }
  if (!response.ok) throw new Error("Không tải được dữ liệu đo của cảnh báo.");
  const data: AiEventHistory = await response.json();
  const metadata=data?.inference_metadata;
  const lifecycle=metadata?.lifecycle;
  const knownWindow=event.schema_version==='1.3' && data?.model_window_known===true && data.window_kind==='model_snapshot_1hz' &&
    metadata?.feature_version==='shared-stress-1hz-v1' && ['shared-model-v1','shared-alert-v2'].includes(metadata.policy_version) &&
    Number.isSafeInteger(metadata.sequence) && metadata.sequence>0 && metadata.nominal_window_ms===60000 &&
    (lifecycle?.version===1 || (lifecycle?.version===2 || lifecycle?.version===3) && Number.isSafeInteger(lifecycle.grace_remaining_ms) &&
      lifecycle.grace_remaining_ms>=0 && lifecycle.grace_remaining_ms<=5200) && [lifecycle.observed_at_boot_ms,lifecycle.window_end_boot_ms,metadata.evaluated_at_boot_ms]
      .every(value=>Number.isSafeInteger(value) && value>=0) &&
    lifecycle.window_end_boot_ms<=metadata.evaluated_at_boot_ms && metadata.evaluated_at_boot_ms<=lifecycle.observed_at_boot_ms &&
    data.window_end_ms===event.end_timestamp_ms-(lifecycle.observed_at_boot_ms-lifecycle.window_end_boot_ms) &&
    data.window_end_ms>=60000 && data.window_start_ms===data.window_end_ms-60000;
  const contextWindow=data?.model_window_known===false && data.window_kind==='observation_context' &&
    data.window_end_ms===event.end_timestamp_ms && data.window_start_ms===Math.max(0,data.window_end_ms-60000);
  if (!data || data.event_id !== event.last_event_id || data.device_id !== event.device_id ||
      data.session_id !== event.session_id || data.boot_id !== event.boot_id || data.data_origin !== event.data_origin ||
      data.firmware_version !== event.firmware_version || data.model_version !== event.model_version ||
      (event.measurement_id!=null&&data.measurement_id!==event.measurement_id) ||
      (!knownWindow && !contextWindow) ||
      !["available", "unavailable"].includes(data.status) || typeof data.truncated !== "boolean" ||
      !Number.isSafeInteger(data.window_start_ms) || data.window_start_ms < 0 ||
      !Array.isArray(data.items) || data.items.length > 1000 || (data.status === "unavailable" && data.items.length > 0)) {
    throw new Error("Lịch sử không khớp thiết bị, phiên hoặc cảnh báo.");
  }
  let previous = -1;
  for (const item of data.items) {
    if (!item || !Number.isSafeInteger(item.id) || item.id < 1 || typeof item.received_at !== "string" ||
        !Number.isFinite(eventTime(item.received_at)) || !isTelemetry(item.telemetry)) throw new Error("Mẫu lịch sử không hợp lệ.");
    const t = item.telemetry;
    if (t.device_id !== event.device_id || t.session_id !== event.session_id || t.data_origin !== event.data_origin ||
        t.firmware_version !== event.firmware_version || t.model_version !== event.model_version ||
        t.schema_version !== event.schema_version || t.timestamp_ms <= previous ||
        (event.measurement_id!=null&&(t.inference?.lifecycle?.version!==3||t.inference.lifecycle.measurement_id!==event.measurement_id)) ||
        t.timestamp_ms < data.window_start_ms || t.timestamp_ms > data.window_end_ms ||
        (knownWindow && t.timestamp_ms===data.window_end_ms)) {
      throw new Error("Mẫu lịch sử nằm ngoài phạm vi cảnh báo.");
    }
    previous = t.timestamp_ms;
  }
  return data;
}

export async function clearAiReports(deviceId: string, signal?: AbortSignal): Promise<void> {
  const base = getApiBaseUrl().replace(/\/$/, "");
  const url = new URL(`${base}/api/v1/reports/ai`);
  url.searchParams.set("device_id", deviceId);
  const send = () => fetch(url, { method: "DELETE", credentials: "include", signal });
  let response = await send();
  if (response.status === 401 && import.meta.env.DEV && typeof window !== "undefined" && isLoopbackHostname(window.location.hostname)) {
    await openLocalSession(signal ?? new AbortController().signal);
    response = await send();
  }
  if (!response.ok) throw new Error("Không xóa được báo cáo.");
}

