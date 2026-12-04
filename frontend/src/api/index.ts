export function isLoopbackHostname(hostname: string): boolean {
  return hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]";
}

export function getApiBaseUrl(): string {
  if (
    typeof window !== "undefined" &&
    window.location?.origin &&
    window.location.protocol.startsWith("http") &&
    (!isLoopbackHostname(window.location.hostname) || window.location.protocol === 'https:')
  ) {
    return window.location.origin;
  }
  return import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
}

export function getWsLiveUrl(): string {
  if (
    typeof window !== "undefined" &&
    window.location?.host &&
    window.location.protocol.startsWith("http") &&
    (!isLoopbackHostname(window.location.hostname) || window.location.protocol === 'https:')
  ) {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}/api/v1/ws/live`;
  }
  return import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/api/v1/ws/live";
}

export const API_BASE_URL = getApiBaseUrl();
