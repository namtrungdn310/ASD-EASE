import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';

let vite, TeacherMobile, withAcknowledgedAlert, isTelemetry;
before(async () => {
  vite = await createServer({configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    server: {middlewareMode: true, hmr: false, ws: false}, logLevel: 'silent'});
  ({TeacherMobile} = await vite.ssrLoadModule('/src/pages/TeacherMobile.tsx'));
  ({withAcknowledgedAlert} = await vite.ssrLoadModule('/src/utils/alertAcknowledgement.ts'));
  ({isTelemetry} = await vite.ssrLoadModule('/src/utils/parseTelemetry.ts'));
});
after(async () => vite?.close());

async function mount(run) {
  const dom = new JSDOM('<div id="root"></div>', {url: 'https://phone.local/#teacher', pretendToBeVisual: true});
  const telemetry = JSON.parse(readFileSync(new URL('../../docs/contracts/lifecycle_v3_selected_example.json', import.meta.url), 'utf8'))[0];
  const life = telemetry.inference.lifecycle;
  telemetry.device_id = 'ESP-001'; telemetry.data_origin = 'DEVICE';
  telemetry.prediction = {state: 'ATTENTION', probability: .96};
  telemetry.inference.raw_probability = .96;
  delete telemetry.inference.explanation;
  Object.assign(life, {measurement_state: 'READY', tier: 'HIGH', grace_remaining_ms: 0, probability_ppm: 960000});
  assert.ok(isTelemetry(telemetry));
  const alert = {alert_id: 'ALERT-1', device_id: telemetry.device_id, session_id: telemetry.session_id,
    measurement_id: life.measurement_id, model_version: telemetry.model_version,
    feature_version: telemetry.inference.feature_version, policy_version: telemetry.inference.policy_version,
    source: 'LIVE_AI', triggered_at: '2026-12-05T00:00:00Z', timestamp_ms: telemetry.timestamp_ms,
    probability: .94, peak_probability: .96, peak_at: '2026-12-05T00:00:10Z',
    acknowledged: false, current_tier: 'HIGH'};
  let status = {tracker: {device_id: telemetry.device_id, session_id: telemetry.session_id,
    measurement_id: life.measurement_id, fresh: true, active_alert: alert, stress_tier: 'HIGH',
    high_hold_seconds: 10, hold_threshold_seconds: 10, probability: .96}, recent_alerts: [alert], telegram: {}};
  const saved = new Map(), timers = new Map(); let nextTimer = 0, defer = false, release;
  const globals = {window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    IS_REACT_ACT_ENVIRONMENT: true, fetch: async url => {
      const path = new URL(url).pathname;
      let data = {};
      if (path.endsWith('/auth/teacher/me')) data = {device_ids: [telemetry.device_id]};
      if (path.endsWith('/teacher/telemetry')) data = {fresh: true, age_ms: 0, telemetry};
      if (path.endsWith('/alerts/status')) {
        data = structuredClone(status);
        if (defer) { defer = false; return new Promise(resolve => { release = () => resolve({ok: true, json: async () => data}); }); }
      }
      if (path.endsWith('/acknowledge')) {
        Object.assign(alert, {acknowledged: true, acknowledged_by: 'Mobile', acknowledged_at: '2026-12-05T00:00:30Z'});
        data = {alert: structuredClone(alert)};
      }
      if (path.endsWith('/reports/ai')) data = {items: [], total: 0, page: 1, page_size: 2};
      return {ok: true, status: 200, json: async () => structuredClone(data)};
    }};
  for (const [key, value] of Object.entries(globals)) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, {value, writable: true, configurable: true});
  }
  dom.window.setTimeout = (fn, ms) => {const id = ++nextTimer; timers.set(id, {fn, ms}); return id;};
  dom.window.clearTimeout = id => timers.delete(id);
  const root = createRoot(dom.window.document.getElementById('root'));
  const poll = async () => act(async () => {
    const due = [...timers].filter(([, timer]) => timer.ms === 500); assert.ok(due.length);
    for (const [id] of due) timers.delete(id);
    await Promise.all(due.map(([, timer]) => timer.fn()));
  });
  const navigate = async page => act(async () => {
    dom.window.history.replaceState(null, '', page === 'monitor' ? '#teacher' : `#teacher/${page}`);
    dom.window.dispatchEvent(new dom.window.HashChangeEvent('hashchange'));
  });
  try {
    await act(async () => root.render(React.createElement(TeacherMobile)));
    await run({dom, alert, telemetry, poll, navigate,
      deferStatus: async () => act(async () => {
        defer = true;
        const due = [...timers].filter(([, timer]) => timer.ms === 500); assert.ok(due.length);
        for (const [id,timer] of due) { timers.delete(id); void timer.fn(); }
      }), releaseStatus: async () => act(async () => release()),
      setStatus: value => {status = value;}, status: () => status});
  } finally {
    await act(async () => root.unmount()); dom.window.close();
    for (const [key, descriptor] of saved) if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
  }
}

test('only monitor shows the live alert; reports/settings stay clean; sensor cards have no plots', async () => mount(async h => {
  assert.ok(h.dom.window.document.querySelector('.mobile-teacher-alert'));
  assert.equal(h.dom.window.document.querySelectorAll('.mobile-sensor-grid .sensor-panel').length, 4);
  assert.equal(h.dom.window.document.querySelector('.mobile-sensor-grid .sensor-visual'), null);
  assert.equal(h.dom.window.document.querySelector('.mobile-device-bar'), null);
  assert.equal(h.dom.window.document.querySelector('.mobile-sensor-grid .metric-quality, .mobile-sensor-grid .sensor-detail, .mobile-sensor-grid svg'), null);
  for (const card of h.dom.window.document.querySelectorAll('.mobile-sensor-grid .sensor-panel')) {
    assert.ok(card.querySelector('.sensor-title'));
    assert.ok(card.querySelector('.sensor-value .sensor-unit'));
    assert.equal(card.children.length, 2, 'only title and value with unit');
  }
  await h.navigate('reports');
  assert.equal(h.dom.window.document.querySelector('.mobile-device-bar'), null);
  assert.equal(h.dom.window.document.querySelector('.report-delete-button').textContent, 'Xóa tất cả');
  assert.equal(h.dom.window.document.querySelector('.teacher-escalation-box'), null);
  assert.doesNotMatch(h.dom.window.document.body.textContent, /Cần xác nhận/);
  await h.navigate('settings');
  assert.equal(h.dom.window.document.querySelector('.mobile-bottom-nav [aria-current="page"]').textContent, 'Thông tin');
  assert.equal(h.dom.window.document.querySelector('.mobile-settings .mobile-device-name').textContent, h.telemetry.device_id);
  assert.equal(h.dom.window.document.querySelector('.teacher-escalation-box'), null);
  assert.doesNotMatch(h.dom.window.document.body.textContent, /Hiển thị|Giữ sáng màn hình/);
  assert.equal(h.dom.window.document.querySelector('.push-settings'), null);
  await h.navigate('monitor');
  assert.ok(h.dom.window.document.querySelector('.mobile-teacher-alert'));
}));

test('peak changes live and a remote acknowledgement removes the button without a reload', async () => mount(async h => {
  assert.equal(h.dom.window.document.querySelector('.teacher-alert-peak strong').textContent, '96%');
  Object.assign(h.alert, {peak_probability: .99, peak_at: '2026-12-05T00:00:20Z'});
  await h.poll();
  assert.equal(h.dom.window.document.querySelector('.teacher-alert-peak strong').textContent, '99%');
  assert.equal(h.dom.window.document.querySelector('.teacher-alert-peak time').dateTime, h.alert.peak_at);
  Object.assign(h.alert, {acknowledged: true, acknowledged_by: 'Laptop'});
  await h.poll();
  assert.equal(h.dom.window.document.querySelector('.teacher-escalation-ack-btn'), null);
  assert.equal(h.dom.window.document.querySelector('.mobile-teacher-alert').dataset.acked, 'true');
}));

test('local ACK wins over an older in-flight poll and keeps short green feedback', async () => mount(async h => {
  await h.deferStatus();
  await act(async () => h.dom.window.document.querySelector('.teacher-escalation-ack-btn').click());
  assert.equal(h.dom.window.document.querySelector('.teacher-escalation-ack-btn'), null);
  const feedback = h.dom.window.document.querySelector('.teacher-action-toast');
  assert.equal(feedback.textContent, 'Đã xác nhận · Đã đồng bộ');
  assert.equal(feedback.dataset.error, 'false');
  await h.releaseStatus();
  assert.equal(h.dom.window.document.querySelector('.teacher-escalation-ack-btn'), null);
}));

test('shared desktop/mobile ACK merge keeps a newer displayed peak and ignores another alert', () => {
  const item = {alert_id: 'A', acknowledged: false, peak_probability: .99};
  const initial = {pending_alert: item, tracker: {active_alert: item}, recent_alerts: [item, {alert_id: 'B', acknowledged: false}]};
  const result = withAcknowledgedAlert(initial, {...item, acknowledged: true, peak_probability: .94, acknowledged_by: 'Laptop'});
  assert.equal(result.tracker.active_alert.acknowledged, true);
  assert.equal(result.tracker.active_alert.peak_probability, .99);
  assert.equal(result.recent_alerts[0].acknowledged_by, 'Laptop');
  assert.equal(result.recent_alerts[1].acknowledged, false);
  assert.equal(result.pending_alert.acknowledged, true);
  assert.equal(initial.tracker.active_alert.acknowledged, false);
});

test('a recorded support request survives expired grace, a new warmup and stale telemetry without becoming a live alarm', async () => mount(async h => {
  const status = h.status();
  status.pending_alert = h.alert;
  status.tracker.fresh = false;
  status.tracker.active_alert = null;
  status.tracker.stress_tier = 'NONE';
  status.tracker.probability = null;
  h.telemetry.prediction = {state: 'UNCERTAIN', probability: null};
  h.telemetry.inference.sequence = 0;
  h.telemetry.inference.evaluated_at_boot_ms = 0;
  h.telemetry.inference.raw_probability = null;
  Object.assign(h.telemetry.inference.lifecycle, {measurement_state: 'WAITING', tier: 'NONE',
    measurement_id: 'NEXT', grace_remaining_ms: 0, window_seconds: 0, window_end_boot_ms: 0,
    window_start_boot_ms: 0, next_inference_ms: 0, probability_ppm: null, model_class: null});
  await h.poll();
  const document = h.dom.window.document;
  assert.ok(document.querySelector('.teacher-escalation-ack-btn'), 'ending a measurement must not erase unacknowledged support');
  assert.notEqual(document.querySelector('.teacher-app').dataset.urgent, 'true');
  assert.equal(document.querySelector('.prediction-status').textContent, 'Chờ đo');
  // A remote ACK hides the pending request even though the live tracker is now another measurement.
  Object.assign(h.alert, {acknowledged: true, acknowledged_by: 'Laptop'});
  status.pending_alert = null;
  await h.poll();
  assert.ok(!document.querySelector('.teacher-escalation-ack-btn'));
}));
