import assert from 'node:assert/strict';
import { after, afterEach, before, test } from 'node:test';
import React, { act } from 'react';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

let server, TeacherPhoneModal, current;
before(async () => {
  server = await createServer({ configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'silent' });
  ({ TeacherPhoneModal } = await server.ssrLoadModule('/src/components/TeacherPhoneModal.tsx'));
});
afterEach(async () => { await current?.dispose(); current = null; });
after(async () => { await server?.close(); });

async function mount({ deviceId = 'ESP32-001', respond, phoneRespond, setupRespond, statusRespond } = {}) {
  const dom = new JSDOM('<button id="trigger">Open</button><div id="root"></div>', { url: 'http://localhost:5173', pretendToBeVisual: true });
  const requests = [], phoneRequests = [], statusRequests = [], copied = [], timers = new Map();
  const originalNow = Date.now;
  let now = originalNow(); Date.now = () => now;
  let timerId = 0, closes = 0;
  dom.window.setTimeout = (callback, delay) => { const id = ++timerId; timers.set(id, { callback, delay }); return id; };
  dom.window.clearTimeout = id => timers.delete(id);
  Object.defineProperty(dom.window.navigator, 'clipboard', { value: { writeText: async text => copied.push(text) }, configurable: true });
  const saved = new Map();
  const globals = { window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, IS_REACT_ACT_ENVIRONMENT: true,
    fetch: async (url, options) => {
      if (String(url) === '/__local/pwa-status') return setupRespond ? setupRespond(options)
        : { ok: true, json: async () => ({ state: 'ready', origin: 'https://asd-ease-test.local:8443' }) };
      if (new URL(url).pathname.startsWith('/api/v1/auth/teacher/sessions')) {
        const request = { url: String(url), options, body: options.body ? JSON.parse(options.body) : undefined };
        phoneRequests.push(request);
        return phoneRespond ? phoneRespond(request) : { ok: true, json: async () => [] };
      }
      if (new URL(url).pathname.startsWith('/api/v1/auth/teacher/pairing/')) {
        const request = { url: String(url), options }; statusRequests.push(request);
        return statusRespond ? statusRespond(request) : { ok: true, json: async () => ({ state: 'available' }) };
      }
      assert.equal(new URL(url).pathname, '/api/v1/auth/teacher/pairing');
      const request = { url: String(url), options, body: JSON.parse(options.body) };
      requests.push(request);
      return respond ? respond(request, requests.length) : response('123456');
    } };
  for (const [key, value] of Object.entries(globals)) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { value, writable: true, configurable: true });
  }
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root'));
  const render = async id => { await act(async () => root.render(React.createElement(TeacherPhoneModal, { deviceId: id, onClose: () => ++closes }))); };
  dom.window.document.getElementById('trigger').focus();
  current = { dom, requests, phoneRequests, statusRequests, copied, timers, render,
    async hide() { await act(async () => root.render(null)); },
    get closes() { return closes; },
    get text() { return dom.window.document.body.textContent; },
    find(label) { return [...dom.window.document.querySelectorAll('button')].find(button => button.textContent.includes(label)); },
    click: async button => { await act(async () => button.click()); },
    async expire(delay) {
      await act(async () => {
        now += delay;
        for (const [id, timer] of [...timers]) if (timer.delay === delay) { timers.delete(id); timer.callback(); }
      });
    },
    async advance(milliseconds) {
      await act(async () => {
        now += milliseconds;
        for (const [id, timer] of [...timers]) if (timer.delay <= milliseconds) { timers.delete(id); timer.callback(); }
      });
    },
    async dispose() {
      try { await act(async () => root.unmount()); assert.equal(timers.size, 0); }
      finally { Date.now = originalNow; dom.window.close(); for (const [key, descriptor] of saved) {
        if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
      } }
    } };
  await render(deviceId);
  return current;
}

function response(pin, expires = 300) {
  return { ok: true, status: 200, json: async () => ({ pair_id: `PAIR-${pin}`, pin, expires_in_seconds: expires,
    public_origin: 'https://asd-ease-test.local:8443' }) };
}

test('phone setup only creates a device-scoped LAN pairing and copies the matching URL/PIN', async () => {
  const h = await mount();
  assert.deepEqual(h.requests.map(request => request.body), [{ device_ids: ['ESP32-001'] }]);
  assert.ok(!/Telegram|Gửi cảnh báo thử|Bot Token/.test(h.text));
  assert.ok(h.text.includes('123 456'));
  assert.ok(h.text.includes('Đã thiết lập HTTPS/PWA trên laptop này.'));
  assert.ok(!h.text.includes('Điện thoại và laptop cần cùng Wi-Fi'));
  await h.click(h.find('Sao chép liên kết'));
  assert.ok(h.copied[0].includes('#teacher?pair=PAIR-123456&pin=123456'));
  assert.ok(h.text.includes('Đã sao chép liên kết'));
  await h.click(h.find('Chép PIN'));
  assert.equal(h.copied[1], '123456');
  assert.equal(h.requests.length, 1, 'copying never sends a test alert or changes pairing');
});

test('missing setup hides pairing and saved phones; generates safe copyable setup commands', async () => {
  let ready = false;
  const h = await mount({ setupRespond: () => ({ ok: true, json: async () => ready
    ? { state: 'ready', origin: 'https://asd-ease-test.local:8443' } : { state: 'missing' } }) });
  assert.ok(h.text.includes('Laptop chưa thiết lập HTTPS/PWA.'));
  assert.equal(h.requests.length, 0);
  assert.equal(h.find('Ghép nối'), undefined);
  assert.equal(h.find('Đã ghép'), undefined);
  assert.equal(h.dom.window.document.querySelector('label[for="pwa-contact-email"]').textContent, 'Nhập email');
  assert.ok(!/Bấm Ctrl\+C|Kiểm tra khi gặp lỗi|Email liên hệ|Dùng cho dịch vụ thông báo/.test(h.text));
  await h.click(h.find('Sinh lệnh'));
  assert.ok(h.text.includes('Nhập email hợp lệ'));
  const input = h.dom.window.document.querySelector('#pwa-contact-email');
  async function enter(value) { await act(async () => {
    Object.getOwnPropertyDescriptor(h.dom.window.HTMLInputElement.prototype, 'value').set.call(input, value);
    input.dispatchEvent(new h.dom.window.Event('input', { bubbles: true }));
  }); }
  await enter('demo@example.com"; malicious');
  await h.click(h.find('Sinh lệnh'));
  assert.equal(h.dom.window.document.querySelector('.command-line'), null);
  await enter('demo@example.com');
  await h.click(h.find('Sinh lệnh'));
  const commandRows = [...h.dom.window.document.querySelectorAll('.command-line')];
  assert.equal(commandRows.length, 2);
  assert.equal(h.find('Sao chép lệnh'), undefined, 'there is no separate copy button');
  for (const row of commandRows) await h.click(row);
  assert.deepEqual(h.copied, [
    'npm run pwa:setup -- --contact "demo@example.com"', 'npm run dev',
  ]);
  assert.equal(commandRows[1].dataset.copied, 'true');
  assert.equal(h.requests.length, 0, 'generating and copying commands never executes setup or pairs a phone');
  ready = true;
  await h.click(h.find('Kiểm tra lại thiết lập'));
  assert.ok(h.find('Ghép nối') && h.find('Đã ghép'));
  assert.equal(h.requests.length, 1);
});

test('setup errors fail closed and an old HTTP backend cannot supply a QR', async () => {
  let state = 'unavailable';
  const h = await mount({ setupRespond: () => state === 'unavailable' ? Promise.reject(Error('offline'))
    : { ok: true, json: async () => ({ state: 'ready', origin: 'https://asd-ease-test.local:8443' }) },
    respond: () => ({ ok: true, json: async () => ({ pair_id: 'OLD', pin: '123456', expires_in_seconds: 300,
      public_origin: 'http://192.168.137.1:5173' }) }) });
  assert.ok(h.text.includes('Chưa kiểm tra được'));
  assert.equal(h.requests.length, 0);
  state = 'ready';
  await h.click(h.find('Thử lại'));
  assert.ok(h.text.includes('Chạy lại npm run dev để áp dụng HTTPS/PWA'));
  assert.equal(h.dom.window.document.querySelector('.teacher-pair-qr'), null);
  assert.equal(h.find('Sao chép liên kết'), undefined);
});

test('pairing counts down and automatically replaces an expired code without repeated creation', async () => {
  const h = await mount({ respond: (_request, index) => response(index === 1 ? '123456' : '654321') });
  assert.equal(h.dom.window.document.querySelector('[role="timer"]').textContent.trim(), '05:00');
  await h.advance(1000);
  assert.equal(h.dom.window.document.querySelector('[role="timer"]').textContent.trim(), '04:59');
  await h.advance(299000);
  assert.equal(h.requests.length, 2);
  assert.equal(h.requests[1].body.previous_pair_id, 'PAIR-123456');
  assert.ok(h.text.includes('654 321'));
  assert.equal(h.dom.window.document.querySelector('[role="timer"]').textContent.trim(), '05:00');
  assert.ok(!h.text.includes('123 456'));
  await h.click(h.find('Sao chép liên kết'));
  assert.ok(h.copied[0].includes('pair=PAIR-654321&pin=654321'));
});

test('used codes refresh only while pairing is visible, and manual change supersedes a late status', async () => {
  let used = false, release;
  const h = await mount({ respond: (_request, index) => response(index === 1 ? '123456' : '654321'),
    statusRespond: () => used ? { ok: true, json: async () => ({ state: 'used' }) }
      : new Promise(resolve => { release = resolve; }) });
  await h.advance(3000);
  assert.equal(h.statusRequests.length, 1);
  await h.click(h.find('Đổi mã'));
  assert.equal(h.requests.length, 2);
  assert.equal(h.statusRequests[0].options.signal.aborted, true);
  await act(async () => release({ ok: true, json: async () => ({ state: 'used' }) }));
  assert.equal(h.requests.length, 2, 'late status from an older code cannot rotate the new one');
  await h.click(h.find('Đã ghép'));
  const calls = h.statusRequests.length;
  await h.advance(310000);
  assert.equal(h.requests.length, 2);
  assert.equal(h.statusRequests.length, calls);
  await h.click(h.find('Ghép nối'));
  assert.equal(h.requests.length, 3, 'returning after expiry creates exactly one code');
  used = true;
  await h.advance(3000);
  assert.equal(h.requests.length, 4, 'backend confirms consumed code before automatic rotation');
});

test('expiry refresh failure stops and offers retry; hidden tabs do not rotate', async () => {
  const h = await mount({ respond: (_request, index) => index === 2 ? Promise.reject(Error('offline')) : response('123456') });
  Object.defineProperty(h.dom.window.document, 'hidden', { value: true, configurable: true });
  await h.advance(301000);
  assert.equal(h.requests.length, 1);
  Object.defineProperty(h.dom.window.document, 'hidden', { value: false, configurable: true });
  await act(async () => h.dom.window.document.dispatchEvent(new h.dom.window.Event('visibilitychange')));
  assert.equal(h.requests.length, 2);
  assert.ok(h.text.includes('Chưa tạo được liên kết'));
  await h.advance(10000);
  assert.equal(h.requests.length, 2, 'failed rotation does not retry in a loop');
  await h.click(h.find('Thử lại'));
  assert.equal(h.requests.length, 3);
});

test('failed pairing offers retry, while an absent device never sends a request', async () => {
  const h = await mount({ respond: (_request, index) => index === 1 ? Promise.reject(Error('offline')) : response('234567') });
  assert.ok(h.text.includes('Chưa tạo được liên kết'));
  await h.click(h.find('Thử lại'));
  assert.ok(h.text.includes('234 567'));
  await h.render(null);
  assert.ok(h.text.includes('Chọn thiết bị'));
  assert.equal(h.requests.length, 2);
});

test('switching devices ignores a late pairing response from the previous device', async () => {
  let release;
  const h = await mount({ respond: (_request, index) => index === 1
    ? new Promise(resolve => { release = resolve; }) : response('654321') });
  assert.ok(h.text.includes('Đang tạo liên kết'));
  await h.render('ESP32-002');
  assert.equal(h.requests[0].options.signal.aborted, true);
  await act(async () => release(response('123456')));
  assert.ok(h.text.includes('654 321'));
  assert.ok(!h.text.includes('123 456'));
  assert.deepEqual(h.requests[1].body.device_ids, ['ESP32-002']);
});

test('dialog can close during loading; Escape and focus restoration remain available', async () => {
  const h = await mount({ respond: () => new Promise(() => {}) });
  const dialog = h.dom.window.document.querySelector('[role="dialog"]');
  assert.equal(h.dom.window.document.activeElement.getAttribute('aria-label'), 'Đóng hộp thoại');
  await act(async () => dialog.dispatchEvent(new h.dom.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  assert.equal(h.closes, 1);
  await act(async () => h.dom.window.document.querySelector('.teacher-modal-backdrop').click());
  assert.equal(h.closes, 2);
  await h.hide();
  assert.equal(h.dom.window.document.activeElement.id, 'trigger');
  assert.equal(h.requests[0].options.signal.aborted, true);
});

function phone(id, name, patch = {}) {
  return { session_id: id, display_name: name, client_label: null, devices: ['ESP32-001'],
    status: 'active', notification_status: 'registered', created_at: Date.now() / 1000,
    last_seen_at: Date.now() / 1000, expires_at: Date.now() / 1000 + 10000, revoked: false, ...patch };
}

test('paired phone list is device-scoped, distinguishes unknown activity, and safely renders labels', async () => {
  const rows = [phone('A', 'iPhone của Trung'), phone('B', '<script>unsafe</script>', { last_seen_at: null, notification_status: 'not_registered' })];
  const h = await mount({ phoneRespond: () => ({ ok: true, json: async () => rows }) });
  assert.equal(h.dom.window.document.querySelector('h2').textContent, 'Điện thoại');
  await h.click(h.find('Đã ghép'));
  assert.equal(new URL(h.phoneRequests[0].url).searchParams.get('device_id'), 'ESP32-001');
  assert.ok(h.text.includes('iPhone của Trung') && h.text.includes('Đang hoạt động'));
  assert.ok(h.text.includes('Chưa ghi nhận hoạt động'));
  assert.ok(!h.text.includes('Chưa hoạt động'));
  assert.ok(!h.text.includes('Thông báo:'));
  assert.equal(h.dom.window.document.querySelector('[data-active="true"]').textContent, 'Đang hoạt động');
  assert.equal(h.dom.window.document.querySelectorAll('.paired-phone').length, 2);
  assert.equal(h.dom.window.document.querySelector('.paired-phones script'), null);
  assert.ok(!h.text.includes('123 456'), 'PIN and saved list do not crowd the same view');
});

test('renaming is persisted, and revoking one phone asks for confirmation before mutating', async () => {
  let rows = [phone('A', 'iPhone'), phone('B', 'Android')];
  const h = await mount({ phoneRespond: request => {
    if (request.options.method === 'PATCH') rows = rows.map(r => r.session_id === 'A' ? { ...r, display_name: request.body.display_name } : r);
    if (request.options.method === 'DELETE') rows = rows.map(r => r.session_id === 'A' ? { ...r, status: 'revoked', revoked: true } : r);
    return { ok: true, json: async () => request.options.method === 'GET' ? rows : {} };
  } });
  await h.click(h.find('Đã ghép'));
  await h.click(h.dom.window.document.querySelector('[aria-label="Đổi tên iPhone"]'));
  const input = h.dom.window.document.querySelector('#phone-display-name');
  await act(async () => {
    Object.getOwnPropertyDescriptor(h.dom.window.HTMLInputElement.prototype, 'value').set.call(input, 'iPhone của Trung');
    input.dispatchEvent(new h.dom.window.Event('input', { bubbles: true }));
  });
  await h.click(h.find('Lưu'));
  const rename = h.phoneRequests.find(r => r.options.method === 'PATCH');
  assert.equal(rename.body.display_name, 'iPhone của Trung');
  assert.ok(h.text.includes('Đã đổi tên điện thoại.'));
  await h.click(h.dom.window.document.querySelector('[aria-label="Thu hồi quyền iPhone của Trung"]'));
  assert.equal(h.phoneRequests.filter(r => r.options.method === 'DELETE').length, 0);
  assert.ok(h.text.includes('Máy này sẽ cần ghép lại.'));
  await h.click(h.dom.window.document.querySelector('.paired-phone-confirm .phone-revoke'));
  const revoke = h.phoneRequests.find(r => r.options.method === 'DELETE');
  assert.ok(revoke.url.endsWith('/A'));
  assert.ok(h.text.includes('Đã thu hồi') && h.text.includes('Android'));
  assert.equal(h.dom.window.document.querySelectorAll('.paired-phone').length, 1);
  assert.equal(h.dom.window.document.querySelector('.paired-phone-heading strong').textContent, 'Android');
  assert.ok(h.dom.window.document.querySelector('[aria-label="Thu hồi quyền Android"]'));
});

test('phone names stay the same as activity expires and resumes; revoked rows never return', async () => {
  let recent = true;
  const h = await mount({ phoneRespond: () => ({ ok: true, json: async () => [
    phone('A', 'iPhone · Safari', { last_seen_at: Date.now() / 1000 - (recent ? 0 : 61) }),
    phone('B', 'REMOVED PHONE', { status: 'revoked', revoked: true }),
    phone('C', 'Expired phone', { status: 'expired', expires_at: Date.now() / 1000 - 1 }),
  ] }) });
  await h.click(h.find('Đã ghép'));
  const first = () => h.dom.window.document.querySelector('.paired-phone');
  assert.equal(first().querySelector('strong').textContent, 'iPhone · Safari');
  assert.equal(first().querySelector('.paired-phone-status').dataset.active, 'true');
  assert.equal(first().querySelectorAll('.paired-phone-status').length, 1);
  assert.equal(first().querySelector('.paired-phone-heading .paired-phone-status'), null);
  assert.ok(!h.text.includes('REMOVED PHONE'));
  assert.equal(h.dom.window.document.querySelectorAll('.paired-phone').length, 2);
  assert.match(h.dom.window.document.querySelectorAll('.paired-phone-status')[1].textContent, /Hoạt động gần nhất:/);
  recent = false;
  await h.expire(10000);
  assert.match(first().querySelector('.paired-phone-status').textContent, /Hoạt động gần nhất: \d{2}:\d{2}:\d{2} · \d{2}\/\d{2}\/\d{4}/);
  assert.equal(first().querySelectorAll('.paired-phone-status').length, 1);
  assert.equal(first().querySelector('strong').textContent, 'iPhone · Safari');
  recent = true;
  await h.expire(10000);
  assert.equal(first().querySelector('.paired-phone-status').textContent, 'Đang hoạt động');
  assert.ok(!first().textContent.includes('Hoạt động gần nhất:'));
  assert.equal(first().querySelector('strong').textContent, 'iPhone · Safari');
});

test('a late list from the previous device is aborted and cannot replace the current view', async () => {
  let release;
  const h = await mount({ phoneRespond: () => new Promise(resolve => { release = resolve; }) });
  await h.click(h.find('Đã ghép'));
  assert.ok(h.text.includes('Đang tải điện thoại'));
  await h.render('ESP32-002');
  assert.equal(h.phoneRequests[0].options.signal.aborted, true);
  await act(async () => release({ ok: true, json: async () => [phone('A', 'OLD PHONE')] }));
  assert.ok(!h.text.includes('OLD PHONE'));
});

test('empty list returns to pairing without removing the device or creating an alarm', async () => {
  const h = await mount();
  await h.click(h.find('Đã ghép'));
  assert.ok(h.text.includes('Chưa có điện thoại đã ghép.'));
  await h.click(h.find('Ghép điện thoại'));
  assert.ok(h.text.includes('123 456'));
  assert.equal(h.requests.length, 1, 'switching views does not rotate the one-time PIN');
});
