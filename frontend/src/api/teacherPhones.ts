import { getApiBaseUrl } from './index';
import { fetchWithOperatorRetry } from './alerts';

export interface PairedPhone {
  session_id: string;
  display_name: string;
  client_label: string | null;
  devices: string[];
  created_at: number | null;
  last_seen_at: number | null;
  expires_at: number;
  revoked: boolean;
  status: 'active' | 'expired' | 'revoked';
  notification_status: 'registered' | 'not_registered' | 'unavailable';
}

async function request(path: string, init: RequestInit, signal?: AbortSignal) {
  const url = new URL(`${getApiBaseUrl().replace(/\/$/, '')}/api/v1/auth/teacher/${path}`);
  const response = await fetchWithOperatorRetry(url, init, signal);
  if (!response.ok) throw Error('PHONE_REQUEST_FAILED');
  return response.json();
}

export async function listPairedPhones(deviceId: string, signal?: AbortSignal): Promise<PairedPhone[]> {
  const data: unknown = await request(`sessions?device_id=${encodeURIComponent(deviceId)}`, { method: 'GET' }, signal);
  if (!Array.isArray(data) || data.some(item => !item || typeof item.session_id !== 'string' ||
      typeof item.display_name !== 'string' || !Array.isArray(item.devices) || !item.devices.includes(deviceId) ||
      !['active', 'expired', 'revoked'].includes(item.status) ||
      !['registered', 'not_registered', 'unavailable'].includes(item.notification_status))) throw Error('INVALID_PHONE_LIST');
  return data.filter(phone => !phone.revoked && phone.status !== 'revoked');
}

export function renamePairedPhone(id: string, displayName: string, signal?: AbortSignal) {
  return request(`sessions/${encodeURIComponent(id)}`, { method: 'PATCH',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ display_name: displayName }) }, signal);
}

export function revokePairedPhone(id: string, signal?: AbortSignal) {
  return request(`sessions/${encodeURIComponent(id)}`, { method: 'DELETE' }, signal);
}

export function sendTeacherHeartbeat(signal: AbortSignal) {
  return request('heartbeat', { method: 'POST' }, signal);
}
