import { getApiBaseUrl, isLoopbackHostname } from "./index";
import { openLocalSession } from "../utils/localSession";

export interface DeviceOption { device_id: string; last_seen_at: string | null }
export const isDeviceId = (value: unknown): value is string => typeof value === "string" &&
  /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value);
const apiRoot = () => {
  const base = getApiBaseUrl().replace(/\/$/, "");
  return base.endsWith("/api/v1") ? base : `${base}/api/v1`;
};

export async function listDevices(signal: AbortSignal): Promise<DeviceOption[]> {
  const response = await fetch(`${apiRoot()}/devices`, {
    method: "GET", credentials: "include", cache: "no-store", signal,
  });
  if (!response.ok) throw new Error("DEVICES_UNAVAILABLE");
  const data: unknown = await response.json();
  if (!Array.isArray(data)) throw new Error("DEVICES_INVALID");
  if (!data.every(row => row && isDeviceId(row.device_id) && ['DEVICE', 'SYNTHETIC'].includes(row.data_origin) &&
    (row.last_seen_at === null || typeof row.last_seen_at === "string" && Number.isFinite(Date.parse(row.last_seen_at)))))
    throw new Error("DEVICES_INVALID");
  return data.filter(row => row.data_origin === 'DEVICE').map(row => ({ device_id: row.device_id, last_seen_at: row.last_seen_at }))
    .sort((a, b) => (Date.parse(b.last_seen_at ?? "") || 0) - (Date.parse(a.last_seen_at ?? "") || 0) || a.device_id.localeCompare(b.device_id));
}

export async function resetDeviceAi(deviceId: string, signal?: AbortSignal, resetKind:'SAME_SUBJECT'|'NEW_SUBJECT'='SAME_SUBJECT',subjectId?:string,restartCapture=false): Promise<{measurement_id?:string}> {
  signal=signal?AbortSignal.any([signal,AbortSignal.timeout(35000)]):AbortSignal.timeout(35000);
  const url = `${apiRoot()}/devices/${encodeURIComponent(deviceId)}/ai-reset`;
  const body=restartCapture?{reset_kind:'SAME_SUBJECT',restart_capture:true,monitoring_id:crypto.randomUUID()}:
    resetKind==='NEW_SUBJECT'?{reset_kind:resetKind,subject_id:subjectId}:null;
  const send = () => fetch(url, { method: "POST", credentials: "include", cache: "no-store", signal,
    ...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}) });
  let response = await send();
  if (response.status === 401 && import.meta.env.DEV && typeof window !== "undefined" && isLoopbackHostname(window.location.hostname)) {
    await openLocalSession(signal ?? new AbortController().signal);
    response = await send();
  }
  if (!response.ok) {
    let detail = "";
    try {
      const body: unknown = await response.json();
      if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch { /* bỏ qua lỗi phân tích phản hồi */ }
    throw new Error(detail || `AI_RESET_FAILED_${response.status}`);
  }
  const operation=await response.json();
  if(typeof operation.command_id!=='string')throw new Error('AI_RESET_INVALID_RESPONSE');
  const deadline=performance.now()+30000;
  while(performance.now()<deadline){
    signal?.throwIfAborted();
    const checked=await fetch(`${url}/${encodeURIComponent(operation.command_id)}`,{
      credentials:'include',cache:'no-store',signal:AbortSignal.any([signal,AbortSignal.timeout(5000)])});
    if(!checked.ok)throw new Error('AI_RESET_STATUS_UNAVAILABLE');
    const status=await checked.json();
    if(status.status==='APPLIED'){
      if(restartCapture && typeof status.measurement_id!=='string')throw new Error('AI_RESET_MEASUREMENT_REQUIRED');
      return {measurement_id:status.measurement_id};
    }
    if(status.status!=='PENDING')throw new Error('AI_RESET_NOT_APPLIED');
    await new Promise(resolve=>setTimeout(resolve,250));
  }
  throw new Error('AI_RESET_TIMEOUT');
}
