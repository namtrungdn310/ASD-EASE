import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

function worker() {
  const handlers = {}, notices = [], opened = [], cached = [], messages = [];
  let activations=0;
  const self = { skipWaiting:async()=>{activations++;}, location: { origin: 'https://192.168.137.1:8443' }, addEventListener: (name, fn) => handlers[name] = fn,
    registration: { showNotification: async (title, options) => notices.push({ title, options }) },
    clients: { claim: async () => {}, matchAll: async () => [{ url: 'https://192.168.137.1:8443/#devices', postMessage: data => messages.push(data) }],
      openWindow: async url => opened.push(url) } };
  const caches = { open: async () => ({ addAll: async urls => cached.push(...urls), put: async () => {}, keys: async () => [] }),
    match: async () => 'OFFLINE', keys: async () => [], delete: async () => {} };
  vm.runInNewContext(readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8'), { self, caches, URL, URLSearchParams, Date,
    fetch: async () => { throw Error('offline'); } });
  async function dispatch(type, data = {}) {
    let work, response;
    handlers[type]({ ...data, waitUntil: promise => work = promise, respondWith: promise => response = promise });
    await work;
    return response && await response;
  }
  return { self, notices, opened, cached, messages, dispatch,activations:()=>activations };
}

test('worker installs static resources and never caches API, auth, PIN or foreign requests', async () => {
  const w = worker(); await w.dispatch('install');
  assert.ok(w.cached.includes('/offline.html'));
  assert.ok(!w.cached.includes('/'));
  for (const path of ['/version.json','/api/v1/alerts/status', '/api/v1/auth/teacher/login', '/__local/session', '/?pin=123456']) {
    assert.equal(await w.dispatch('fetch', { request: { method: 'GET', url: w.self.location.origin + path, mode: 'navigate' } }), undefined);
  }
  assert.equal(await w.dispatch('fetch', { request: { method: 'GET', url: w.self.location.origin+'/', mode: 'navigate' } }), 'OFFLINE');
});

test('a new worker only activates on an explicit same-origin page message',async()=>{
  const w=worker();await w.dispatch('install');assert.equal(w.activations(),0);
  await w.dispatch('message',{data:{type:'ASD_ACTIVATE_UPDATE'},source:{url:'https://evil.test'}});
  assert.equal(w.activations(),0);
  await w.dispatch('message',{data:{type:'ASD_ACTIVATE_UPDATE'},source:{url:w.self.location.origin+'/#teacher'}});
  assert.equal(w.activations(),1);
});

test('push uses minimal trusted text, stable alert tag, and wakes the foreground page', async () => {
  const w = worker();
  await w.dispatch('push', { data: { json: () => ({ version: 1, alert_id: 'A1', device_id: 'ESP-001', expires_at: Date.now()+60000, body:'untrusted' }) } });
  assert.equal(w.notices.length, 1);
  assert.equal(w.notices[0].options.tag, 'asd-alert-A1');
  assert.equal(w.notices[0].options.renotify, false);
  assert.ok(!w.notices[0].options.body.includes('untrusted'));
  assert.equal(w.messages[0].type, 'ASD_ALERT_REFRESH');
});

test('late push is visibly marked historical; malformed payload cannot create a notification', async () => {
  const w = worker();
  for (const payload of [null, {}, {version:1, alert_id:'../secret', device_id:'X'}]) {
    await w.dispatch('push', { data: { json: () => payload } });
  }
  assert.equal(w.notices.length, 0);
  await w.dispatch('push', { data: { json: () => ({version:1,alert_id:'A1',device_id:'ESP-001',expires_at:1}) } });
  assert.ok(w.notices[0].title.includes('trước đó'));
});

test('notification opens teacher interface without replacing laptop dashboard or trusting external URLs', async () => {
  const w = worker(); let closed = false;
  await w.dispatch('notificationclick', { notification: { close: () => closed=true,
    data: { device_id:'ESP-001',alert_id:'A1',url:'https://evil.test' } } });
  assert.ok(closed);
  assert.equal(w.opened[0], w.self.location.origin+'/#teacher?device=ESP-001&alert=A1');
});
