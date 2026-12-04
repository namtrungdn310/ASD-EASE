/* Cache only static application assets, never credentials or live data. */
const CACHE = 'asd-ease-static-v1';
const STATIC = ['/offline.html', '/manifest.webmanifest', '/icons/pwa-192.png', '/icons/pwa-512.png'];
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(STATIC)));
});
self.addEventListener('message', event => {
  // Worker mới chỉ hoạt động ngay khi trang cùng origin yêu cầu rõ.
  if (event.data?.type === 'ASD_ACTIVATE_UPDATE' && event.source?.url
      && new URL(event.source.url).origin === self.location.origin) {
    event.waitUntil(self.skipWaiting());
  }
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key.startsWith('asd-ease-static-') && key !== CACHE) await caches.delete(key);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin || url.search || url.pathname === '/version.json' || url.pathname.startsWith('/api/') || url.pathname.startsWith('/__local/')) return;
  if (event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).catch(() => caches.match('/offline.html')));
  } else if (STATIC.includes(url.pathname) || /^\/assets\/[A-Za-z0-9_.-]+$/.test(url.pathname)) {
    event.respondWith((async () => {
      const hit = await caches.match(event.request);
      if (hit) return hit;
      const response = await fetch(event.request);
      if (response.ok && response.type === 'basic') {
        const cache = await caches.open(CACHE);
        await cache.put(event.request, response.clone());
        const keys = await cache.keys();
        const assets = keys.filter(key => new URL(key.url).pathname.startsWith('/assets/'));
        for (const key of assets.slice(0, Math.max(0, assets.length - 96))) await cache.delete(key);
      }
      return response;
    })());
  }
});
self.addEventListener('push', event => {
  event.waitUntil((async () => {
    let payload;
    try { payload = event.data.json(); } catch { return; }
    if (!payload || payload.version !== 1 || !/^[A-Za-z0-9_-]{1,80}$/.test(payload.alert_id) || !/^[A-Za-z0-9_-]{1,64}$/.test(payload.device_id)) return;
    const expired = !Number.isFinite(payload.expires_at) || payload.expires_at < Date.now();
    // Still present a visible, non-urgent message if a provider delivers late.
    // Web Push on iOS must not be used as an invisible background task.
    await self.registration.showNotification(expired ? 'ASD-EASE · Cảnh báo trước đó' : 'ASD-EASE · Căng thẳng mức cao', {
      body: expired ? 'Mở ứng dụng để kiểm tra trạng thái mới nhất.' : `Thiết bị ${payload.device_id} cần giáo viên quan sát và hỗ trợ.`,
      icon: '/icons/pwa-192.png', badge: '/icons/pwa-192.png',
      tag: `asd-alert-${payload.alert_id}`, renotify: false,
      data: { alert_id: payload.alert_id, device_id: payload.device_id },
    });
    for (const client of await self.clients.matchAll({ type: 'window', includeUncontrolled: true })) {
      client.postMessage({ type: 'ASD_ALERT_REFRESH', device_id: payload.device_id });
    }
  })());
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const data = event.notification.data || {};
    const query = new URLSearchParams();
    if (/^[A-Za-z0-9_-]{1,64}$/.test(data.device_id)) query.set('device', data.device_id);
    if (/^[A-Za-z0-9_-]{1,80}$/.test(data.alert_id)) query.set('alert', data.alert_id);
    const target = `${self.location.origin}/#teacher?${query}`;
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const existing = windows.find(client => new URL(client.url).origin === self.location.origin && new URL(client.url).hash.startsWith('#teacher'));
    if (existing) {
      try { const page = await existing.navigate(target); if (page) { await page.focus(); return; } } catch { /* A window may close during navigation. */ }
    }
    await self.clients.openWindow(target);
  })());
});
