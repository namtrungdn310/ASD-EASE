import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';

let server, currentTeacherAlert, Dashboard;
const key = '__asdCurrentAlertRegression';
before(async () => {
  server = await createServer({ configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false }, logLevel: 'silent',
    plugins: [{ name: 'current-alert-network-fixture', enforce: 'pre',
      resolveId(id) {
        if (id === '../hooks/useLiveTelemetry') return '\0alert-live';
        if (id === '../hooks/useDeviceSession') return '\0alert-session';
        if (id === '../hooks/useDatasetCapture') return '\0alert-capture';
        if (id === '../hooks/useAlertSound') return '\0alert-sound';
      },
      load(id) {
        if (id === '\0alert-live') return `export const useLiveTelemetry=()=>globalThis.${key}.snapshot;`;
        if (id === '\0alert-session') return 'export const useDeviceSession=()=>({session:null,verified:true,error:""});';
        if (id === '\0alert-capture') return 'export const useDatasetCapture=()=>({pendingCapture:null,captureError:null});';
        if (id === '\0alert-sound') return `export const useDesktopAlertSound=id=>{
          globalThis.${key}.soundAlert=id;return {soundState:'ready',soundArmed:true,toggleSound(){},
          prepareForConnection(){globalThis.${key}.connectionOrder.push('audio');}};};`;
      } }] });
  ({ currentTeacherAlert } = await server.ssrLoadModule('/src/utils/currentTeacherAlert.ts'));
  ({ Dashboard } = await server.ssrLoadModule('/src/pages/Dashboard.tsx'));
});
after(async () => server?.close());

function sample() {
  const t = JSON.parse(readFileSync(new URL('../../docs/contracts/lifecycle_v3_selected_example.json', import.meta.url), 'utf8'))[0];
  t.device_id = 'ESP32-001'; t.session_id = 'SESSION-NEW'; t.data_origin = 'DEVICE';
  t.prediction = { state: 'ATTENTION', probability: .94 };
  Object.assign(t.inference.lifecycle, { measurement_id: '3', measurement_state: 'READY',
    window_seconds: 60, grace_remaining_ms: 0, tier: 'HIGH' });
  return t;
}
function alert(t, patch = {}) {
  return { alert_id: 'CONFIRMED', source: 'LIVE_AI', acknowledged: false, hold_seconds: 10,
    device_id: t.device_id, session_id: t.session_id, measurement_id: t.inference.lifecycle.measurement_id,
    model_version: t.model_version, feature_version: t.inference.feature_version,
    policy_version: t.inference.policy_version, ...patch };
}

test('an unacknowledged previous session/measurement cannot become a current alarm', () => {
  const t = sample();
  for (const patch of [{ session_id: 'SESSION-OLD' }, { measurement_id: '5' }, { device_id: 'OTHER' },
    { model_version: 'old' }, { feature_version: 'old' }, { policy_version: 'old' },
    { source: 'TEST' }, { measurement_id: undefined }]) {
    const a = alert(t, patch), before = structuredClone(a);
    assert.equal(currentTeacherAlert(a, t, true), null);
    assert.deepEqual(a, before, 'history and acknowledgement are never mutated');
  }
  assert.equal(currentTeacherAlert(alert(t), t, true, 'OTHER'), null);
});

test('warming/waiting and no model/synthetic data do not revive even a matching old alert', () => {
  for (const state of ['WARMING', 'WAITING', 'WAITING_HR']) {
    const t = sample(), a = alert(t);
    t.inference.lifecycle.measurement_state = state;
    assert.equal(currentTeacherAlert(a, t, true), null);
  }
  for (const patch of [{ prediction: { state: 'CALIBRATING', probability: null } },
    { prediction: { state: 'UNCERTAIN', probability: null } }, { model_version: 'none' }, { data_origin: 'SYNTHETIC' }]) {
    const t = Object.assign(sample(), patch);
    assert.equal(currentTeacherAlert(alert(t), t, true), null);
  }
  assert.equal(currentTeacherAlert(alert(sample()), null, true), null);
  assert.equal(currentTeacherAlert(alert(sample()), sample(), false), null);
});

test('a genuine current alert survives grace/calming until acknowledgement without creating another alert', () => {
  const t = sample(), a = alert(t);
  assert.equal(currentTeacherAlert(a, t, true), a);
  t.inference.lifecycle.measurement_state = 'GRACE';
  t.inference.lifecycle.grace_remaining_ms = 5000;
  assert.equal(currentTeacherAlert(a, t, true), a);
  t.inference.lifecycle.measurement_state = 'READY';
  t.prediction = { state: 'NORMAL', probability: .4 };
  assert.equal(currentTeacherAlert(a, t, true), a);
  a.acknowledged = true;
  assert.equal(currentTeacherAlert(a, t, true), a, 'the panel can show acknowledgement; the header/sound must not alarm');
});

test('desktop header, AI panel and sound share the current measurement during warmup/reset/reconnect', async () => {
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://localhost:5173/#devices', pretendToBeVisual: true });
  let statusAlert, clock = 0;
  const saved = new Map(), timers = new Map();
  for (const [name, value] of Object.entries({ window: dom.window, document: dom.window.document,
    navigator: dom.window.navigator, IS_REACT_ACT_ENVIRONMENT: true,
    fetch: async () => ({ ok: true, status: 200, json: async () => ({ tracker: {
      active_alert: statusAlert }, recent_alerts: statusAlert ? [statusAlert] : [], telegram: {} }) }) })) {
    saved.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
    Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  }
  dom.window.setTimeout = (fn, ms) => { const id = ++clock; timers.set(id, { fn, ms }); return id; };
  dom.window.clearTimeout = id => timers.delete(id);
  dom.window.setInterval = () => ++clock;
  dom.window.clearInterval = () => {};
  const t = sample();
  globalThis[key] = { connectionOrder: [], snapshot: { telemetry: t, points: [], connectionStatus: 'live', monitoring: true,
    deviceIds: [t.device_id], selectedDeviceId: t.device_id, receivedAtMs: performance.now(),
    connectDevice() { globalThis[key].connectionOrder.push('connect'); } } };
  const root = createRoot(dom.window.document.getElementById('root'));
  const render = () => act(async () => root.render(React.createElement(Dashboard)));
  const poll = async () => act(async () => {
    const entry = [...timers.entries()].find(([, item]) => item.ms === 500);
    assert.ok(entry, 'alert poll exists'); timers.delete(entry[0]); await entry[1].fn();
  });
  const button = () => [...dom.window.document.querySelectorAll('.teacher-phone-button')]
    .find(item => item.textContent === 'Điện thoại');
  const expectAlarm = value => {
    assert.equal(button().getAttribute('data-alert'), String(value));
    assert.equal(Boolean(button().querySelector('.teacher-phone-dot')), value);
    assert.equal(globalThis[key].soundAlert, value ? 'CONFIRMED' : null);
  };
  try {
    statusAlert = alert(t, { session_id: 'SESSION-OLD', measurement_id: '5' });
    t.prediction = { state: 'CALIBRATING', probability: null };
    t.inference.lifecycle.measurement_state = 'WARMING';
    await render(); expectAlarm(false);
    assert.ok(dom.window.document.querySelector('.teacher-escalation-ack-btn'), 'recorded support request remains until acknowledged; it is not a live alarm');

    statusAlert = alert(t);
    await poll(); expectAlarm(false); // Even identical metadata cannot alarm during warmup.
    t.prediction = { state: 'ATTENTION', probability: .94 };
    t.inference.lifecycle.measurement_state = 'READY';
    await render(); expectAlarm(true);
    assert.ok(dom.window.document.querySelector('.teacher-escalation-box'));

    t.inference.lifecycle.measurement_id = '4';
    t.inference.lifecycle.measurement_state = 'WARMING';
    t.prediction = { state: 'CALIBRATING', probability: null };
    await render(); expectAlarm(false);
    assert.ok(dom.window.document.querySelector('.teacher-escalation-ack-btn'), 'recorded support request remains until acknowledged; it is not a live alarm');
    assert.equal(statusAlert.acknowledged, false, 'reset must preserve unresolved history');

    t.inference.lifecycle.measurement_state = 'READY';
    t.prediction = { state: 'ATTENTION', probability: .94 };
    await render(); expectAlarm(false); // Prior measurement cannot drive the live alarm after warming completes.
    statusAlert = alert(t); await poll(); expectAlarm(true);
    statusAlert.acknowledged = true; await poll(); expectAlarm(false);
    statusAlert = alert(t); await poll(); expectAlarm(true);
    globalThis[key].snapshot.monitoring = false;
    globalThis[key].snapshot.connectionStatus = 'stale';
    await render(); expectAlarm(false);
    await act(async () => dom.window.document.querySelector('.device-connect-button').click());
    assert.deepEqual(globalThis[key].connectionOrder, ['audio', 'connect'], 'prepare audio in the Connect gesture before starting asynchronous device work');
  } finally {
    await act(async () => root.unmount()); dom.window.close(); delete globalThis[key];
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor); else delete globalThis[name];
    }
  }
});
