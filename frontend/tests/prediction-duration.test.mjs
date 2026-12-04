import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

let server, advancePredictionDuration, predictionDurationSeconds, StateCard;
before(async () => {
  server = await createServer({ root: fileURLToPath(new URL('../', import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'silent' });
  ({ advancePredictionDuration, predictionDurationSeconds } = await server.ssrLoadModule('/src/utils/predictionDuration.ts'));
  ({ StateCard } = await server.ssrLoadModule('/src/components/StateCard.tsx'));
});
after(async () => { await server?.close(); });

const packet = (seconds, measurement = 'M1') => ({ device_id: 'ESP32-001', session_id: 'SESSION-1',
  data_origin: 'DEVICE', firmware_version: '0.5.4-shared32-rr', model_version: 'shared_lr_all15_wesad_v2',
  timestamp_ms: seconds * 1000, inference: { feature_version: 'shared-stress-1hz-v1', policy_version: 'shared-alert-v2',
    lifecycle: { version: 3, measurement_id: measurement, observed_at_boot_ms: seconds * 1000,
      window_start_boot_ms: 0, window_end_boot_ms: 60000 } } });
const advance = (anchor, second, tier = 'MODERATE', enabled = true, paused = false) =>
  advancePredictionDuration(anchor, packet(second), tier, enabled, paused);

test('duration starts at one only for an alert; new tier and normal restart the counter', () => {
  assert.equal(advance(null, 100, 'NONE'), null);
  let anchor = advance(null, 100);
  assert.equal(predictionDurationSeconds(anchor), 1);
  anchor = advance(anchor, 101);
  assert.equal(predictionDurationSeconds(anchor), 2);
  assert.equal(predictionDurationSeconds(advance(anchor, 102, 'HIGH')), 1);
  assert.equal(advance(anchor, 102, 'NONE'), null);
  assert.equal(predictionDurationSeconds(advance(null, 103)), 1);
});

test('duration survives more than a 60-second chart window, with exact minute formatting', () => {
  let anchor = null;
  for (let second = 100; second <= 193; second++) anchor = advance(anchor, second);
  assert.equal(predictionDurationSeconds(anchor), 94);
  for (const [duration, expected] of [[1, '1 giây'], [60, '1 phút'], [94, '1 phút 34 giây']]) {
    const html = renderToStaticMarkup(React.createElement(StateCard, {
      state: 'ATTENTION', stressTier: 'MODERATE', modelVersion: 'model', live: true, durationSeconds: duration,
    }));
    assert.ok(html.includes(expected));
  }
});

test('grace pauses duration without counting lost-signal time or restarting on a duplicate packet', () => {
  let anchor = advance(null, 100);
  anchor = advance(anchor, 101);
  const duplicated = advance(anchor, 101);
  assert.equal(predictionDurationSeconds(duplicated), 2);
  anchor = advance(duplicated, 102, 'MODERATE', true, true);
  anchor = advance(anchor, 104, 'MODERATE', true, true);
  assert.equal(predictionDurationSeconds(anchor, 4000), 2);
  anchor = advance(anchor, 105);
  assert.equal(predictionDurationSeconds(anchor), 2);
  anchor = advance(anchor, 106);
  assert.equal(predictionDurationSeconds(anchor), 3);
});

test('disconnect, measurement change, reboot and long packet gaps cannot carry an old counter', () => {
  let anchor = advance(null, 100);
  anchor = advance(anchor, 101);
  assert.equal(advance(anchor, 102, 'MODERATE', false), null);
  assert.equal(predictionDurationSeconds(advance(null, 102)), 1);
  assert.equal(predictionDurationSeconds(advancePredictionDuration(anchor, packet(102, 'M2'), 'MODERATE', true, false)), 1);
  assert.equal(predictionDurationSeconds(advance(anchor, 1)), 1);
  assert.equal(predictionDurationSeconds(advance(anchor, 110)), 1);
  assert.equal(predictionDurationSeconds(null), null);
});

test('between packets duration advances by seconds, not by render count', () => {
  const anchor = advance(null, 100);
  assert.equal(predictionDurationSeconds(anchor, 999), 1);
  assert.equal(predictionDurationSeconds(anchor, 1000), 2);
  assert.equal(predictionDurationSeconds(anchor, 1000), 2);
});
