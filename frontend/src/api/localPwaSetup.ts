export type LocalPwaSetup = { state: 'missing' | 'incomplete' } | { state: 'ready'; origin: string };

export async function getLocalPwaSetup(signal: AbortSignal): Promise<LocalPwaSetup> {
  const response = await fetch('/__local/pwa-status', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]) });
  if (!response.ok) throw Error('LOCAL_SETUP_UNAVAILABLE');
  const value = await response.json();
  if (value.state === 'missing' || value.state === 'incomplete') return { state: value.state };
  if (value.state === 'ready' && typeof value.origin === 'string') {
    const origin = new URL(value.origin);
    if (origin.protocol === 'https:' && value.origin === origin.origin) return { state: 'ready', origin: origin.origin };
  }
  throw Error('INVALID_LOCAL_SETUP');
}
