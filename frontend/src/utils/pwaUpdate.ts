export function validPwaVersion(value: unknown): value is { protocol_version: number; build_id: string } {
  return typeof value === 'object' && value !== null && (value as { protocol_version?: number }).protocol_version === 1
    && /^[a-f0-9]{64}$/.test(String((value as { build_id?: string }).build_id ?? ''));
}

// Updating the page does not require replacing its service worker first.
// Navigation already uses network-first; a build query also bypasses old caches.
export async function preparePwaPageUpdate(signal: AbortSignal): Promise<URL> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal.addEventListener('abort', abort, { once: true });
  if (signal.aborted) controller.abort();
  const timer = window.setTimeout(abort, 8000);
  try {
    // A publish may occur between the two requests. Retry that race once.
    for (let attempt = 0; attempt < 2; attempt++) {
      const options: RequestInit = { cache: 'no-store', credentials: 'omit', signal: controller.signal };
      const metadata = await fetch('/version.json', options);
      if (!metadata.ok) throw Error('PWA_VERSION_UNAVAILABLE');
      const version: unknown = await metadata.json();
      if (!validPwaVersion(version)) throw Error('PWA_VERSION_INVALID');
      const page = await fetch('/index.html', options);
      if (!page.ok) throw Error('PWA_PAGE_UNAVAILABLE');
      const html = new window.DOMParser().parseFromString(await page.text(), 'text/html');
      const build = html.querySelector<HTMLMetaElement>('meta[name="asd-build-id"]')?.content;
      if (build !== version.build_id) continue;
      if (controller.signal.aborted) throw Error('PWA_UPDATE_CANCELLED');
      const target = new URL(window.location.href);
      target.searchParams.set('pwa_build', version.build_id);
      return target;
    }
    throw Error('PWA_PUBLISH_CHANGED');
  } finally {
    window.clearTimeout(timer);
    signal.removeEventListener('abort', abort);
  }
}
