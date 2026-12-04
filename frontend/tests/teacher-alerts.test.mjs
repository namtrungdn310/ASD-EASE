import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { mkdtempSync, writeFileSync, unlinkSync, rmdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import { localSessionMiddleware } from "../dev/local-session.mjs";

let server, evaluateStressTierTransition, computeLiveStressEvaluation, PredictionPanel, updateTelemetryStream;

const tempDir = mkdtempSync(join(tmpdir(), "asd-teacher-pair-test-"));
const credentialsFile = join(tempDir, "backend.env");
const secretToken = "operator-secret-" + "z".repeat(40);
writeFileSync(credentialsFile, `OPERATOR_TOKEN=${secretToken}\n`);

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  ({ evaluateStressTierTransition, computeLiveStressEvaluation } = await server.ssrLoadModule("/src/utils/stressTier.ts"));
  ({ PredictionPanel } = await server.ssrLoadModule("/src/components/PredictionPanel.tsx"));
  ({ updateTelemetryStream } = await server.ssrLoadModule("/src/utils/telemetryStream.ts"));
});

after(async () => {
  await server?.close();
  unlinkSync(credentialsFile);
  rmdirSync(tempDir);
});

const makeTel = (sec, state, probability) => ({
  device_id: "ESP32-001",
  session_id: "S-DEMO",
  timestamp_ms: sec * 1000,
  firmware_version: "0.4.8",
  model_version: "wesad_lr_v1_folded",
  data_origin: "DEVICE",
  schema_version: "1.0",
  hr_bpm: 98,
  gsr: { raw: 2250, delta: 0.1 },
  movement: { score: 0.18 },
  signal_quality: { ppg: 0.9, gsr: 0.95, imu: 0.98 },
  prediction: { state, probability },
});

test("3-tier hysteresis transitions match exact 80% / 90% / <=85% / <=65% thresholds", () => {
  let tier = "NONE";
  tier = evaluateStressTierTransition(tier, "NORMAL", 0.79);
  assert.equal(tier, "NONE");

  tier = evaluateStressTierTransition(tier, "ATTENTION", 0.80);
  assert.equal(tier, "MODERATE");

  // Hysteresis holds MODERATE in 66%..89%
  tier = evaluateStressTierTransition(tier, "ATTENTION", 0.71);
  assert.equal(tier, "MODERATE");

  // <= 65% returns to NONE
  tier = evaluateStressTierTransition(tier, "NORMAL", 0.65);
  assert.equal(tier, "NONE");

  // >= 90% jumps to HIGH
  tier = evaluateStressTierTransition(tier, "ATTENTION", 0.92);
  assert.equal(tier, "HIGH");

  // > 85% holds HIGH
  tier = evaluateStressTierTransition(tier, "ATTENTION", 0.86);
  assert.equal(tier, "HIGH");

  // 65.1%..85% drops HIGH -> MODERATE cleanly (including 85% and 74%)
  tier = evaluateStressTierTransition(tier, "ATTENTION", 0.85);
  assert.equal(tier, "MODERATE");
  tier = evaluateStressTierTransition("HIGH", "ATTENTION", 0.74);
  assert.equal(tier, "MODERATE");

  // <= 65% drops HIGH -> NONE
  tier = evaluateStressTierTransition("HIGH", "NORMAL", 0.60);
  assert.equal(tier, "NONE");
});

test("PredictionPanel distinguishes Mức vừa (silent on phone) vs Mức cao 10s teacher escalation", () => {
  let stream = null;
  stream = updateTelemetryStream(stream, makeTel(10, "ATTENTION", 0.84), 10000);
  const moderateHtml = renderToStaticMarkup(
    React.createElement(PredictionPanel, { telemetry: stream.telemetry, points: stream.points, live: true })
  );
  assert.ok(moderateHtml.includes("Căng thẳng"));
  assert.ok(moderateHtml.includes("<strong>Căng thẳng vừa</strong>"));
  assert.ok(!moderateHtml.includes("teacher-escalation-box"));
  assert.ok(!moderateHtml.includes("Chưa gửi cảnh báo về điện thoại giáo viên"));

  // Escalate to HIGH (92%) for 5s -> shows X/10s verification
  for (let sec = 11; sec <= 16; sec++) {
    stream = updateTelemetryStream(stream, makeTel(sec, "ATTENTION", 0.92), sec * 1000);
  }
  const verifyingHtml = renderToStaticMarkup(
    React.createElement(PredictionPanel, { telemetry: stream.telemetry, points: stream.points, live: true })
  );
  assert.ok(verifyingHtml.includes("Mức cao"));
  assert.ok(verifyingHtml.includes("<strong>Cần theo dõi</strong>"));
  assert.ok(verifyingHtml.includes("5/10s"));

  // Reach 10s continuous HIGH -> escalates to teacher phone!
  for (let sec = 17; sec <= 21; sec++) {
    stream = updateTelemetryStream(stream, makeTel(sec, "ATTENTION", 0.93), sec * 1000);
  }
  const eval10 = computeLiveStressEvaluation(stream.telemetry, stream.points, true, true, "ATTENTION");
  assert.equal(eval10.tier, "HIGH");
  assert.equal(eval10.highHoldSeconds, 10);
  assert.equal(eval10.escalatedToTeacher, true);

  const alertedHtml = renderToStaticMarkup(
    React.createElement(PredictionPanel, { telemetry: stream.telemetry, points: stream.points, live: true })
  );
  assert.ok(!alertedHtml.includes("Đã gửi cảnh báo Telegram"));
  const confirmedHtml = renderToStaticMarkup(React.createElement(PredictionPanel, {
    telemetry: stream.telemetry, points: stream.points, live: true,
    activeTeacherAlert: { alert_id: "A1", device_id: "ESP32-001", session_id: "S-DEMO",
      source: "LIVE_AI", telegram_sent: true, hold_seconds: 10 },
  }));
  assert.ok(confirmedHtml.includes("Đã ghi nhận cảnh báo"));
  assert.ok(!confirmedHtml.includes('giây mức cao được backend ghi nhận'));
  assert.ok(!confirmedHtml.includes('Hoãn 3 phút'));
  assert.ok(!confirmedHtml.includes('Telegram'));
});

test("removed LAN dev pairing routes cannot issue an operator cookie", async () => {
  const middleware = localSessionMiddleware({ credentialsFile, fetchImpl: async () => { throw Error("must not call auth"); } });
  for (const url of ["/__local/teacher-access", "/__local/teacher-pair"]) {
    let next = false;
    const response = { setHeader() { throw Error("must not set cookie"); }, end() { throw Error("must not authenticate"); } };
    await middleware({ method: "POST", url, headers: {}, socket: { remoteAddress: "192.168.1.88" } }, response, () => { next = true; });
    assert.equal(next, true);
  }
});
