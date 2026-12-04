import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
let vite, useTeacherMetrics, isTelemetry, MobileDevice, PredictionPanel, updateTelemetryStream, formatProbability;
before(async () => {
  vite = await createServer({configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    server: {middlewareMode: true, hmr: false, ws: false}, logLevel: 'silent'});
  ({useTeacherMetrics} = await vite.ssrLoadModule('/src/hooks/useTeacherMetrics.ts'));
  ({isTelemetry} = await vite.ssrLoadModule('/src/utils/parseTelemetry.ts'));
  ({MobileDevice} = await vite.ssrLoadModule('/src/components/MobileDevice.tsx'));
  ({PredictionPanel} = await vite.ssrLoadModule('/src/components/PredictionPanel.tsx'));
  ({updateTelemetryStream} = await vite.ssrLoadModule('/src/utils/telemetryStream.ts'));
  ({formatProbability} = await vite.ssrLoadModule('/src/utils/probability.ts'));
});
after(async () => vite?.close());
function fixture() {
  const value = JSON.parse(readFileSync(new URL('../../docs/contracts/lifecycle_v3_selected_example.json', import.meta.url), 'utf8'))[0];
  value.device_id = 'ESP-001'; value.data_origin = 'DEVICE'; return value;
}
test('mobile honours firmware warmup/grace and never shows stale predictions as live', () => {
  const sample = fixture(); sample.hr_bpm = 78;
  const tracker = {device_id: sample.device_id, measurement_id: '8', fresh: true, stress_tier: 'MODERATE', probability: .85};
  const render = live => renderToStaticMarkup(React.createElement(MobileDevice,
    {stream: updateTelemetryStream(null, sample, 1000), live, nowMs: 1000, tracker}));
  sample.prediction.state = 'CALIBRATING';
  Object.assign(sample.inference.lifecycle, {measurement_state: 'WARMING', window_seconds: 20, next_inference_ms: 40000});
  assert.match(render(true), /Đang hiệu chuẩn/);
  assert.equal(new JSDOM(render(true)).window.document.querySelector('.prediction-status').textContent, 'Đang hoạt động');
  assert.match(render(true), /\(40s\)/);
  assert.doesNotMatch(render(true), /85%/);
  sample.prediction.state = 'ATTENTION';
  Object.assign(sample.inference.lifecycle, {measurement_state: 'GRACE', grace_remaining_ms: 5000});
  assert.equal(new JSDOM(render(true)).window.document.querySelector('.prediction-status').textContent, 'Chờ đo');
  assert.match(render(true), /\(40s \| 5s\)/);
  assert.doesNotMatch(render(true), /85%/);
  Object.assign(sample.inference.lifecycle, {measurement_state: 'READY', grace_remaining_ms: 0});
  assert.match(render(true), /Căng thẳng vừa/);
  assert.match(render(true), /85%/);
  assert.doesNotMatch(render(true), /Cập nhật sau/);
  assert.match(render(true), /Mô hình:/);
  assert.ok(render(true).includes(sample.model_version));
  assert.match(render(false), /Chờ đo/);
  assert.doesNotMatch(render(false), /85%|78\.0/);
});

test('display precision never rounds a sub-threshold probability into the next tier', () => {
  for (const [value, expected] of [[0, '0%'], [.799999, '79,9%'], [.8, '80%'],
    [.896781, '89,6%'], [.899999, '89,9%'], [.9, '90%'], [.999999, '99,9%'], [1, '100%']]) {
    assert.equal(formatProbability(value), expected);
  }
  for (const value of [null, undefined, NaN, Infinity, -.1, 1.1]) assert.equal(formatProbability(value), '—');
  const sample = fixture();
  const tracker = {device_id: sample.device_id, measurement_id: sample.inference.lifecycle.measurement_id,
    fresh: true, stress_tier: 'MODERATE', probability: .896781};
  const html = renderToStaticMarkup(React.createElement(MobileDevice, {
    stream: updateTelemetryStream(null, sample, 1000), live: true, nowMs: 1000, tracker,
  }));
  assert.match(html, /Căng thẳng vừa/);
  assert.match(html, /89,6%/);
  assert.doesNotMatch(html, /90%/);
});

test('desktop and mobile both mark live calibration active while keeping its probability hidden', () => {
  const telemetry=fixture();
  telemetry.prediction={state:'CALIBRATING',probability:null};
  const life=telemetry.inference.lifecycle;
  Object.assign(life,{measurement_state:'WARMING',window_seconds:20,next_inference_ms:40000});
  const tracker={device_id:telemetry.device_id,session_id:telemetry.session_id,
    measurement_id:life.measurement_id,model_version:telemetry.model_version,
    feature_version:telemetry.inference.feature_version,policy_version:telemetry.inference.policy_version,
    fresh:true,probability:null,stress_tier:'NONE'};
  const html=renderToStaticMarkup(React.createElement(PredictionPanel,{
    deviceId:telemetry.device_id,telemetry,points:[],live:true,alertTracker:tracker,onViewDetails(){},
  }));
  const document=new JSDOM(html).window.document;
  assert.equal(document.querySelector('.prediction-status').textContent,'Đang hoạt động');
  assert.match(document.body.textContent,/Đang hiệu chuẩn/);
  assert.doesNotMatch(document.body.textContent,/%/);
});

test('mobile combines the paused AI timer and live grace timer without restarting either', () => {
  const sample = fixture();
  sample.prediction.state = 'NORMAL';
  Object.assign(sample.inference.lifecycle, {measurement_state: 'GRACE', next_inference_ms: 8000, grace_remaining_ms: 5000});
  const tracker = {device_id: sample.device_id, measurement_id: sample.inference.lifecycle.measurement_id, fresh: true, stress_tier: 'NONE', probability: .22};
  const stream = updateTelemetryStream(null, sample, 1000);
  const render = nowMs => renderToStaticMarkup(React.createElement(MobileDevice, {stream, live: true, nowMs, tracker}));
  assert.match(render(1000), /\(8s \| 5s\)/);
  assert.match(render(2000), /\(8s \| 4s\)/);
  assert.match(render(5000), /\(8s \| 1s\)/);
  assert.doesNotMatch(render(6000), /role="timer"|Bình thường/);
});

test('model metadata survives a stale stream without reviving predictions or using another device', () => {
  const sample = fixture();
  sample.prediction = {state: 'ATTENTION', probability: .85};
  const stream = updateTelemetryStream(null, sample, 1000);
  const tracker = {device_id: sample.device_id, model_version: sample.model_version, fresh: false, stress_tier: 'MODERATE', probability: .85};
  const render = (values = {}) => renderToStaticMarkup(React.createElement(MobileDevice,
    {stream, live: false, nowMs: 7000, tracker, deviceId: sample.device_id, ...values}));
  assert.ok(render().includes(`Mô hình: ${sample.model_version}`));
  assert.doesNotMatch(render(), /85%|Căng thẳng vừa/);
  assert.ok(render({stream: null}).includes(`Mô hình: ${sample.model_version}`));
  assert.ok(render({deviceId: 'OTHER-DEVICE'}).includes('Mô hình: —'));
  sample.model_version = 'none';
  assert.ok(render().includes('Mô hình: —')); // Fresh device metadata overrides an older tracker name.
});
test('phone charts deduplicate polls, split measurement scopes, expire live values and reject late previous devices', async () => {
  const dom = new JSDOM('<div id="root"></div>', {url: 'https://phone.local/#teacher'});
  const saved = new Map(); let response = {fresh: true, age_ms: 0, telemetry: fixture()}, deferred;
  assert.ok(isTelemetry(response.telemetry));
  for (const [key, value] of Object.entries({window: dom.window, document: dom.window.document,
    navigator: dom.window.navigator, IS_REACT_ACT_ENVIRONMENT: true, fetch: async () => {
      if (deferred) return new Promise(resolve => { deferred.release = () => resolve({ok: true, json: async () => response}); });
      return {ok: true, json: async () => structuredClone(response)};
    }})) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, {value, configurable: true, writable: true});
  }
  const timers = new Map(); let timerId = 0, result;
  dom.window.setTimeout = (fn, ms) => { const id = ++timerId; timers.set(id, {fn, ms}); return id; };
  dom.window.clearTimeout = id => timers.delete(id);
  function Harness({device = 'ESP-001', now = performance.now()}) { result = useTeacherMetrics(device, true, now); return null; }
  const root = createRoot(dom.window.document.getElementById('root'));
  const render = async props => act(async () => root.render(React.createElement(Harness, props)));
  const poll = async () => act(async () => { const [id, timer] = [...timers.entries()].at(-1); timers.delete(id); await timer.fn(); });
  try {
    await render({}); assert.equal(result.live, true); assert.equal(result.stream.points.length, 1);
    await poll(); assert.equal(result.stream.points.length, 1); // Polling the same packet is not a sample.
    response.telemetry.timestamp_ms += 1000;
    response.telemetry.inference.lifecycle.observed_at_boot_ms += 1000;
    await poll(); assert.equal(result.stream.points.length, 2);
    response.telemetry.inference.lifecycle.measurement_id = '9';
    response.telemetry.timestamp_ms += 1000;
    response.telemetry.inference.lifecycle.observed_at_boot_ms += 1000;
    await poll(); assert.equal(result.stream.points.length, 1);
    await render({now: performance.now() + 6000}); assert.equal(result.telemetry, null); assert.equal(result.live, false);
    deferred = {};
    // Leave an old request in flight, then change the selected device.
    const [id, timer] = [...timers.entries()].at(-1); timers.delete(id);
    let oldPoll;
    await act(async () => { oldPoll = timer.fn(); });
    const releaseOld = deferred.release;
    deferred = null; response = {fresh: false, age_ms: 6000, telemetry: null};
    await render({device: 'ESP-002'});
    await act(async () => { releaseOld(); await oldPoll; });
    assert.equal(result.stream, null); assert.equal(result.telemetry, null);
    response = {fresh: true, age_ms: 0, telemetry: fixture()};
    await poll(); assert.equal(result.stream, null); // Wrong device cannot populate charts.
  } finally {
    await act(async () => root.unmount()); dom.window.close();
    for (const [key, descriptor] of saved) { if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key]; }
  }
});
