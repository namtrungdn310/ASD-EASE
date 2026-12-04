import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';

let server, useTeacherPresence;
before(async () => {
  server = await createServer({ configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false }, logLevel: 'silent' });
  ({ useTeacherPresence } = await server.ssrLoadModule('/src/hooks/useTeacherPresence.ts'));
});
after(async () => server?.close());

test('only visible authenticated phone activity is recorded; errors do not block the page and unmount cancels timers', async () => {
  const dom = new JSDOM('<div id="root"></div>', { url: 'https://test.local:8443/#teacher', pretendToBeVisual: true });
  let hidden = false, failed = false;
  Object.defineProperty(dom.window.document, 'hidden', { get: () => hidden });
  const saved = new Map(), requests = [], timers = new Map(); let next = 0;
  dom.window.setTimeout = (fn, ms) => { const id = ++next; timers.set(id, { fn, ms }); return id; };
  dom.window.clearTimeout = id => timers.delete(id);
  for (const [name, value] of Object.entries({ window: dom.window, document: dom.window.document,
    navigator: dom.window.navigator, IS_REACT_ACT_ENVIRONMENT: true, fetch: async (url, options) => {
      requests.push({ url: String(url), options });
      if (failed) throw Error('offline');
      return { ok: true, json: async () => ({ recorded: true }) };
    } })) {
    saved.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
    Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  }
  function Harness({ enabled }) { useTeacherPresence(enabled); return React.createElement('p', null, 'Page remains usable'); }
  const root = createRoot(dom.window.document.getElementById('root'));
  const render = enabled => act(async () => root.render(React.createElement(Harness, { enabled })));
  const tick = () => act(async () => { const [id, timer] = [...timers.entries()].find(([, t]) => t.ms === 30000); timers.delete(id); await timer.fn(); });
  try {
    await render(false); assert.equal(requests.length, 0);
    await render(true); assert.equal(requests.length, 1);
    assert.equal(requests[0].options.method, 'POST');
    assert.ok(requests[0].url.endsWith('/auth/teacher/heartbeat'));
    hidden = true; await tick(); assert.equal(requests.length, 1);
    hidden = false;
    await act(async () => dom.window.document.dispatchEvent(new dom.window.Event('visibilitychange')));
    assert.equal(requests.length, 2);
    failed = true; await tick(); assert.equal(requests.length, 3);
    assert.match(dom.window.document.body.textContent, /Page remains usable/);
    await render(false);
    assert.equal(timers.size, 0);
    assert.equal(requests.at(-1).options.signal.aborted, true);
  } finally {
    await act(async () => root.unmount()); dom.window.close();
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor); else delete globalThis[name];
    }
  }
});
