let pending: Promise<ServiceWorkerRegistration> | null = null;

export function ensurePwaWorker(): Promise<ServiceWorkerRegistration> {
  if (!window.isSecureContext || !('serviceWorker' in navigator)) return Promise.reject(Error('PWA_REQUIRES_HTTPS'));
  if (!import.meta.env.PROD) return Promise.reject(Error('PWA_REQUIRES_BUILD'));
  if (!pending) {
    let timer: number;
    const installation = navigator.serviceWorker.register('/sw.js', { scope: '/', updateViaCache: 'none' })
      .then(() => navigator.serviceWorker.ready);
    pending = new Promise<ServiceWorkerRegistration>((resolve, reject) => {
      timer = window.setTimeout(() => reject(Error('PWA_INSTALL_TIMEOUT')), 10000);
      installation.then(resolve, reject);
    }).finally(() => window.clearTimeout(timer)).catch(error => { pending = null; throw error; });
  }
  return pending;
}

export function isIosBrowser(): boolean {
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
}

export function isStandalone(): boolean {
  return window.matchMedia('(display-mode: standalone)').matches || Boolean((navigator as Navigator & { standalone?: boolean }).standalone);
}
