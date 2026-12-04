import { getApiBaseUrl } from './index';
import { fetchWithOperatorRetry } from './alerts';

export interface PushConfig { enabled: boolean; public_key: string; public_origin: string; }

async function request(path: string, method = 'GET', body?: unknown, signal?: AbortSignal) {
  const response = await fetchWithOperatorRetry(new URL(`${getApiBaseUrl().replace(/\/$/, '')}/api/v1/alerts/push/${path}`), {
    method, ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
  }, signal);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw Error(typeof data.detail === 'string' ? data.detail : 'PUSH_REQUEST_FAILED');
  }
  return response.json();
}

export const fetchPushConfig = (signal?: AbortSignal): Promise<PushConfig> => request('config', 'GET', undefined, signal);
export const fetchPushStatus = (endpoint: string, signal?: AbortSignal): Promise<{ subscribed: boolean; device_ids: string[] }> => request('status', 'POST', { endpoint }, signal);
export const registerPush = (subscription: PushSubscription, deviceIds: string[], signal?: AbortSignal) => {
  const data = subscription.toJSON();
  return request('subscriptions', 'POST', { endpoint: data.endpoint, keys: data.keys, device_ids: deviceIds }, signal);
};
export const removePush = (endpoint: string) => request('subscriptions', 'DELETE', { endpoint });
