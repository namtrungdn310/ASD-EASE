import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

let server, eventTime, listAiReportPage, clearAiReports, getAiEventHistory, AiReports, formatDuration, reportReason, reportWindowTicks, buildEventWindowData, buildEventHeartRateData, PredictionPanel, Dashboard, updateTelemetryStream, resetStreamAiWindow;
const workspaceFixture = "__asdWorkspaceNavigationTest";
before(async () => {
  server = await createServer({ root: fileURLToPath(new URL("../", import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false }, appType: "custom",
    plugins: [{ name: "workspace-test-hooks", enforce: "pre",
      resolveId(id) {
        if (id === "../hooks/useLiveTelemetry") return "\0workspace-live-fixture";
        if (id === "../hooks/useDeviceSession") return "\0workspace-session-fixture";
      },
      load(id) {
        if (id === "\0workspace-live-fixture") return `import { useEffect } from "react";
          export function useLiveTelemetry() {
            useEffect(() => { globalThis.${workspaceFixture}.mounts++; return () => { globalThis.${workspaceFixture}.unmounts++; }; }, []);
            return globalThis.${workspaceFixture}.snapshot;
          }`;
        if (id === "\0workspace-session-fixture") return 'export function useDeviceSession() { return {session:null,verified:true,error:""}; }';
      } }],
  });
  ({ eventTime, listAiReportPage, clearAiReports, getAiEventHistory } = await server.ssrLoadModule("/src/api/reports.ts"));
  ({ AiReports } = await server.ssrLoadModule("/src/pages/AiReports.tsx"));
  ({ formatDuration } = await server.ssrLoadModule("/src/utils/duration.ts"));
  ({ reportReason, reportWindowTicks, buildEventWindowData, buildEventHeartRateData } = await server.ssrLoadModule("/src/utils/reportHistory.ts"));
  ({ PredictionPanel } = await server.ssrLoadModule("/src/components/PredictionPanel.tsx"));
  ({ Dashboard } = await server.ssrLoadModule("/src/pages/Dashboard.tsx"));
  ({ updateTelemetryStream, resetStreamAiWindow } = await server.ssrLoadModule("/src/utils/telemetryStream.ts"));
});
after(async () => { await server?.close(); });
const event = (id, second, patch = {}) => ({ id, last_event_id: id, device_id: "ESP-001", session_id: "SESSION-A", state: "ATTENTION",
  boot_id: "BOOT-A", data_origin: "DEVICE", firmware_version: "test-fw", model_version: "test-model", schema_version: "1.0",
  end_timestamp_ms: second * 1000, duration_ms: 0, time_basis: "backend_received_at", inference_count: null, history_available: true,
  record_count: 1, reason: null, ended_at: `2026-11-15T00:00:${String(second).padStart(2, "0")}`, probability: .7, timestamp_ms: second * 1000, created_at: `2026-11-15T00:00:${String(second).padStart(2, "0")}`, ...patch });

test("report history treats backend naive times as UTC", () => {
  assert.equal(eventTime("2026-11-15T00:00:00"), Date.parse("2026-11-15T00:00:00Z"));
  assert.equal(eventTime("2026-11-15T07:00:00+07:00"), Date.parse("2026-11-15T00:00:00Z"));

});

test("report API selects the current device and excludes normal, unknown and invalid probabilities", async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url.searchParams.get("device_id"), "ESP-001");
      assert.equal(url.searchParams.get("page"), "2");
      assert.equal(url.pathname, "/api/v1/reports/ai");
      assert.equal(options.credentials, "include");
      return { ok: true, status: 200, json: async () => ({ total: 25, page: 2, page_size: 10, items: [event(1, 1), event(2, 2, { state: "NORMAL" }),
        event(3, 3, { state: "UNCERTAIN", probability: null }), event(4, 4, { device_id: "ESP-OTHER" }),
        event(5, 5, { probability: 1.1 }), event(6, 6, { probability: null })] }) };
    };
    const result = await listAiReportPage("ESP-001", 2, new AbortController().signal);
    assert.deepEqual(result.items.map(row => row.id), [1]);
  } finally { globalThis.fetch = original; }
});

test("report empty state is honest and current AI panel no longer contains history", () => {
  const report = renderToStaticMarkup(React.createElement(AiReports, { deviceId: null }));
  assert.ok(report.includes("Chi tiết cảnh báo"));
  assert.ok(report.includes("0 kết quả"));
  assert.ok(report.includes("Lý do"));
  assert.ok(!report.includes("Những thời điểm cần chú ý"));
  assert.ok(!report.includes("Cảnh báo nghiêm trọng"));
  const current = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: null, live: false }));
  assert.ok(current.includes("Dự đoán AI"));
  assert.ok(!current.includes("Lịch sử"));
});

test('shared reports retain distinct inference counts rather than filtering every row out',async()=>{
  const original=globalThis.fetch;
  try{
    globalThis.fetch=async()=>({ok:true,json:async()=>({total:1,page:1,page_size:10,
      items:[event(1,12,{record_count:11,inference_count:2})]})});
    const result=await listAiReportPage('ESP-001',1,new AbortController().signal);
    assert.equal(result.items.length,1);
    assert.equal(result.items[0].inference_count,2);
  }finally{globalThis.fetch=original;}
});

test("formatDuration formats seconds <= 59 and minutes + seconds > 59", () => {
  assert.equal(formatDuration(0), "0 giây");
  assert.equal(formatDuration(25), "25 giây");
  assert.equal(formatDuration(59), "59 giây");
  assert.equal(formatDuration(60), "1 phút");
  assert.equal(formatDuration(75), "1 phút 15 giây");
  assert.equal(formatDuration(120), "2 phút");
  assert.equal(formatDuration(135), "2 phút 15 giây");
});

test("missing explanation stays unknown regardless of probability", () => {
  assert.equal(reportReason({ reason: "Tùy biến" }), "Tùy biến");
  for (const probability of [.4, .58, .75, .99]) assert.equal(reportReason({ reason: null, probability }), "Chưa lưu lý do cảnh báo");
  assert.equal(reportReason({ reason: "  " }), "Chưa lưu lý do cảnh báo");
});

test('report window uses six ten-second intervals without extending a shorter saved window', () => {
  assert.deepEqual(reportWindowTicks(53000,113000),[53000,63000,73000,83000,93000,103000,113000]);
  assert.deepEqual(reportWindowTicks(0,12000),[0,10000,12000]);
  assert.deepEqual(reportWindowTicks(3000,3000),[3000]);
  assert.deepEqual(reportWindowTicks(3,1),[]);
});

const historyFrame = (timestamp_ms, hr_bpm) => ({
  schema_version: "1.1", device_id: "ESP-001", session_id: "SESSION-A", timestamp_ms, data_origin: "DEVICE",
  firmware_version: "test-fw", model_version: "test-model", hr_bpm,
  gsr: { raw: 1800, delta: null }, movement: { score: null,
    acceleration: { x: -1, y: 0, z: 9.8 }, angular_velocity: { x: 0, y: 0, z: 0 } },
  signal_quality: { ppg: .8, gsr: .9, imu: 1 }, prediction: { state: "ATTENTION", probability: .7 },
});
const historyResponse = (e, frames = []) => ({ event_id: e.last_event_id, device_id: e.device_id,
  session_id: e.session_id, boot_id: e.boot_id, data_origin: e.data_origin,
  firmware_version: e.firmware_version, model_version: e.model_version,
  window_start_ms: Math.max(0, e.end_timestamp_ms - 60000), window_end_ms: e.end_timestamp_ms,
  window_kind: "observation_context", model_window_known: false, truncated: false,
  status: "available", items: frames.map((t, i) => ({ id: i + 1, received_at: "2026-12-02T00:00:00Z", telemetry: t })) });

test('detail follows the exact inference explaining the peak, not the last packet of the episode',async()=>{
  const original=globalThis.fetch;
  const e=event(1,80,{schema_version:'1.1',timestamp_ms:60000,last_event_id:12,end_timestamp_ms:80000,
    reason_event_id:5,reason_timestamp_ms:70000});
  globalThis.fetch=async url=>{
    assert.equal(url.pathname,'/api/v1/reports/ai/5/history');
    return {ok:true,json:async()=>historyResponse({...e,last_event_id:5,end_timestamp_ms:70000},[historyFrame(69000,85)])};
  };
  try{
    const history=await getAiEventHistory(e,new AbortController().signal);
    assert.equal(history.event_id,5);
    assert.equal(history.window_end_ms,70000);
  }finally{globalThis.fetch=original;}
});

test('shared history uses the recorded boot to session offset and excludes the window end',async()=>{
  const original=globalThis.fetch;
  const e=event(1,12,{timestamp_ms:72000,end_timestamp_ms:72000,schema_version:'1.3'});
  const frame={...historyFrame(69000,82),schema_version:'1.3',inference:null,
    signal_quality:{method:'engineering-v2',window_ms:8000,
      hr:{score:.8,reason:'ok'},gsr:{score:.9,reason:'ok'},
      acceleration:{score:1,reason:'ok'},rotation:{score:1,reason:'ok'}}};
  const metadata={sequence:2,evaluated_at_boot_ms:80000,nominal_window_ms:60000,
    feature_version:'shared-stress-1hz-v1',policy_version:'shared-model-v1',
    raw_probability:.7,calibrated_probability:null,reason_code:'PARTIAL_EVIDENCE',
    lifecycle:{version:1,window_seconds:60,next_inference_ms:8000,
      observed_at_boot_ms:82000,window_end_boot_ms:80000,tier:'NONE'}};
  let data={...historyResponse(e,[frame]),window_start_ms:10000,window_end_ms:70000,
    model_window_known:true,window_kind:'model_snapshot_1hz',inference_metadata:metadata};
  try{
    globalThis.fetch=async()=>({ok:true,json:async()=>data});
    assert.equal((await getAiEventHistory(e,new AbortController().signal)).window_end_ms,70000);
    metadata.lifecycle={...metadata.lifecycle,version:2,grace_remaining_ms:0};
    assert.equal((await getAiEventHistory(e,new AbortController().signal)).window_end_ms,70000);
    data={...data,window_end_ms:71000};
    await assert.rejects(getAiEventHistory(e,new AbortController().signal));
    data={...data,window_end_ms:70000,items:[{id:1,received_at:'2026-12-02T00:00:00Z',telemetry:{...frame,timestamp_ms:70000}}]};
    await assert.rejects(getAiEventHistory(e,new AbortController().signal));
  }finally{globalThis.fetch=original;}
});

test("report points use only saved device timestamps, keep null HR and mark packet gaps", () => {
  assert.deepEqual(buildEventWindowData(null).points, []);
  const e = event(1, 12, { schema_version: "1.1" });
  const history = historyResponse(e, [historyFrame(1000, 82), historyFrame(2000, null), historyFrame(9000, 84)]);
  const result = buildEventWindowData(history);
  assert.deepEqual(result.points.map(p => p.time), [1000, 2000, 2001, 9000]);
  assert.deepEqual(result.points.map(p => p.hr), [82, null, null, 84]);
  assert.equal(result.points[2].gsr, null);
  assert.equal(result.points[0].ax, -1);
  assert.ok(result.points.every(p => !("hrForecast" in p)));
  assert.equal(result.windowEndMs, 12000); // Không dùng UTC nhận gói làm OX.
});

test('report replays HR continuation without changing saved values or bridging packet gaps', () => {
  const e = event(1, 30);
  const frames = Array.from({length:17}, (_,i) => ({...historyFrame((i+1)*1000,i===0?80:null),firmware_version:'0.5.4-shared32-rr'}));
  const history = historyResponse(e, frames);
  const before = JSON.stringify(history);
  const points = buildEventHeartRateData(history);
  assert.equal(points[1].hr,null);
  assert.equal(points[1].hrForecast,80);
  assert.equal(points[15].hrForecast,80);
  assert.equal(points[16].hrForecast,null);
  assert.equal(JSON.stringify(history),before);
  const gap = buildEventHeartRateData(historyResponse(e,[frames[0],frames[1],frames[9]]));
  assert.equal(gap.at(-1).hrForecast,null);
  assert.equal(gap.find(p=>p.time===2001).hrForecast,null);
  assert.ok(buildEventHeartRateData(historyResponse(e,[historyFrame(1000,80),historyFrame(2000,null)]))
    .every(p=>p.hrForecast===null));
});

test('report continuation stops at lost contact and measurement changes, using actual beat age', () => {
  const e = event(1, 30);
  const frame = (at, hr, measurement='1', noContact=false) => ({...historyFrame(at,hr),schema_version:'1.3',
    signal_quality:{hr:{reason:noContact?'no_contact':'ok'}},
    inference:{lifecycle:{version:3,measurement_id:measurement,measurement_state:noContact?'GRACE':'READY',
      observed_at_boot_ms:at+5000,hr_measured_at_boot_ms:6000}}});
  const contact = buildEventHeartRateData(historyResponse(e,[frame(3000,80),frame(4000,null),frame(5000,null,'1',true)]));
  assert.equal(contact[1].hrForecast,80);
  assert.equal(contact[2].hrForecast,null);
  const changed = buildEventHeartRateData(historyResponse(e,[frame(3000,80),frame(4000,null,'2')]));
  assert.equal(changed[1].hrForecast,null);
  const aged = buildEventHeartRateData(historyResponse(e,Array.from({length:15},(_,i)=>frame((i+3)*1000,i===0?80:null))));
  assert.equal(aged.at(-1).hrForecast,null); // Beat at 1s, not the packet at 3s.
});

test("history API validates boot, source, model, range and per-sample identity", async () => {
  const original = globalThis.fetch;
  const e = event(1, 12, { schema_version: "1.1" });
  let data = historyResponse(e, [historyFrame(1000, 82), historyFrame(2000, null)]);
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url.pathname, "/api/v1/reports/ai/1/history");
      assert.equal(url.searchParams.get("device_id"), "ESP-001");
      assert.equal(options.credentials, "include");
      return { ok: true, json: async () => data };
    };
    assert.equal((await getAiEventHistory(e, new AbortController().signal)).items[1].telemetry.hr_bpm, null);
    for (const patch of [{ boot_id: "BOOT-OTHER" }, { data_origin: "SYNTHETIC" }, { model_version: "different" },
                         { event_id: 8 }, { window_end_ms: 13000 }]) {
      data = { ...historyResponse(e), ...patch };
      await assert.rejects(getAiEventHistory(e, new AbortController().signal));
    }
    for (const patch of [{ device_id: "ESP-OTHER" }, { session_id: "OTHER" }, { hr_bpm: "82" },
                         { timestamp_ms: 15000 }, { model_version: "different" }]) {
      data = historyResponse(e, [{ ...historyFrame(1000, 82), ...patch }]);
      await assert.rejects(getAiEventHistory(e, new AbortController().signal));
    }
    data = historyResponse(e, [historyFrame(2000, 81), historyFrame(1000, 82)]);
    await assert.rejects(getAiEventHistory(e, new AbortController().signal));
  } finally { globalThis.fetch = original; }
});

test("report ignores a late previous selection and reloads saved history on remount", async () => {
  const { JSDOM } = await import("jsdom");
  const { createRoot } = await import("react-dom/client");
  const dom = new JSDOM('<div id="root"></div>', { url: "http://localhost:5173/#reports" });
  const saved = new Map();
  class ResizeObserverFixture {
    constructor(callback) { this.callback = callback; }
    observe() { this.callback([{ contentRect: { width: 480, height: 140 } }]); }
    unobserve() {}
    disconnect() {}
  }
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document,
    HTMLElement: dom.window.HTMLElement, ResizeObserver: ResizeObserverFixture, IS_REACT_ACT_ENVIRONMENT: true })) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
  }
  const originalFetch = globalThis.fetch;
  const a = event(1, 12, { schema_version: "1.1" });
  const b = event(2, 13, { boot_id: null, model_version: null, firmware_version: null, schema_version: null,
                         data_origin: "UNKNOWN", history_available: false, reason: 'Đóng góp tăng điểm: nhóm nhịp tim.' });
  let releaseOld, oldSignal, loaded = false, root, poll;
  const nativeTimeout = dom.window.setTimeout.bind(dom.window);
  dom.window.setTimeout = (fn, ms, ...args) => {
    if (ms === 5000) { poll = fn; return 123456; }
    return nativeTimeout(fn,ms,...args);
  };
  let rows = [a,b];
  globalThis.fetch = async (url, options) => {
    if (url.pathname === "/api/v1/reports/ai") return { ok: true, json: async () => ({ items: rows, total: rows.length, page: 1, page_size: 10 }) };
    if (url.pathname.endsWith("/1/history")) {
      if (!loaded) {
        oldSignal = options.signal;
        return new Promise(resolve => { releaseOld = resolve; });
      }
      return { ok: true, json: async () => historyResponse(a, [historyFrame(1000, 82), historyFrame(2000, null)]) };
    }
    return { ok: true, json: async () => ({ ...historyResponse(b), status: "unavailable" }) };
  };
  const container = dom.window.document.getElementById("root");
  try {
    root = createRoot(container);
    await React.act(async () => { root.render(React.createElement(AiReports, { deviceId: "ESP-001" })); });
    assert.equal(container.querySelectorAll("tbody tr").length, 2);
    assert.equal(container.querySelectorAll('th[scope="col"]').length,5);
    assert.equal(container.querySelector('.report-table-body').tagName, 'TBODY');
    assert.equal(container.querySelector('.report-table-body thead'), null, 'column names stay outside the scrolling records');
    assert.equal(container.querySelector('.report-table-body').tabIndex, 0, 'records can be scrolled with the keyboard');
    assert.ok(container.querySelector('.report-reason').textContent.includes('Chưa lưu lý do cảnh báo'));
    assert.ok(container.querySelectorAll('.report-reason')[1].textContent.includes('Đóng góp tăng điểm: nhóm nhịp tim.'));
    assert.equal(container.querySelector('.report-select-button').getAttribute('aria-pressed'),'true');
    assert.equal(container.querySelector('tr[role="button"]'),null,'table rows keep native table semantics');
    assert.equal(container.querySelector('.report-state .report-status').textContent,'Căng thẳng');
    assert.ok(container.querySelector('.report-state small').textContent.includes('Chưa rõ mức'));
    assert.equal(container.querySelector('.report-tier-tag'),null,'status is a single contained label');
    await React.act(async () => container.querySelectorAll("tbody tr")[1].click());
    assert.equal(oldSignal.aborted, true);
    assert.ok(container.textContent.includes("Không có dữ liệu đo đã lưu"));
    await React.act(async () => releaseOld({ ok: true, json: async () => historyResponse(a, [historyFrame(1000, 199)]) }));
    assert.ok(container.textContent.includes("Không có dữ liệu đo đã lưu"));
    assert.equal(container.querySelector(".sensor-charts-container"), null);
    await React.act(async () => root.unmount());
    loaded = true;
    root = createRoot(container);
    await React.act(async () => { root.render(React.createElement(AiReports, { deviceId: "ESP-001" })); });
    assert.equal(container.querySelectorAll(".report-sensor-chart-card").length, 3);
    assert.ok(container.querySelector(".recharts-surface"));
    assert.ok(!container.textContent.includes("Nhịp duy trì"));
    assert.ok(!container.textContent.includes("PPG tăng cao"));
    rows=[event(3,14),a,b];
    await React.act(async()=>poll());
    const selected=container.querySelectorAll('.report-select-button');
    assert.equal(selected[0].getAttribute('aria-pressed'),'false');
    assert.equal(selected[1].getAttribute('aria-pressed'),'true','a new row must not steal the current detail selection');
  } finally {
    if (root) await React.act(async () => root.unmount());
    dom.window.close();
    globalThis.fetch = originalFetch;
    for (const [key, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  }
});

test("PredictionPanel displays countdown for CALIBRATING (60s) and NORMAL/ATTENTION (10s)", () => {
  const baseTelemetry = {
    device_id: "ESP-001", session_id: "S-1", timestamp_ms: 60000,
    firmware_version: "1.0", model_version: "wesad_lr_v1_folded", data_origin: "DEVICE",
    schema_version: "1.2", hr_bpm: 75, gsr: { raw: 1500, delta: 0 },
    movement: { score: 0.1 },
    signal_quality: { hr: { status: "good", score: 0.9 }, gsr: { status: "good", score: 0.9 }, motion: { status: "good", score: 0.9 } },
    prediction: { state: "CALIBRATING", probability: null }
  };

  // CALIBRATING with 1 sample -> (60s)
  const calibPoints1 = [{ time: 1, predictionState: "CALIBRATING", probability: null }];
  const htmlCalib1 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: baseTelemetry, points: calibPoints1, live: true }));
  assert.ok(htmlCalib1.includes("Đang hiệu chuẩn"));
  assert.ok(htmlCalib1.includes("(60s)"));

  // CALIBRATING with 20 samples -> (41s)
  const calibPoints20 = Array.from({ length: 20 }, (_, i) => ({ time: i + 1, predictionState: "CALIBRATING", probability: null }));
  const htmlCalib20 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: baseTelemetry, points: calibPoints20, live: true }));
  assert.ok(htmlCalib20.includes("(41s)"));

  // During contact grace, show its explicit countdown rather than the paused warmup timer.
  const looseTelemetry = {
    ...baseTelemetry,
    signal_quality: { ...baseTelemetry.signal_quality, hr: { status: "unavailable", score: 0, reason: "no_contact" } }
  };
  const loosePoints1 = [
    ...Array.from({ length: 10 }, (_, i) => ({ time: i + 1, predictionState: "CALIBRATING", probability: null })),
    { time: 11, predictionState: "CALIBRATING", probability: null, hrNoContact: true }
  ];
  const htmlLoose1 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: looseTelemetry, points: loosePoints1, live: true }));
  assert.ok(htmlLoose1.includes("Chờ tín hiệu: 5s"));

  const loosePoints2 = [
    ...Array.from({ length: 10 }, (_, i) => ({ time: i + 1, predictionState: "CALIBRATING", probability: null })),
    { time: 11, predictionState: "CALIBRATING", probability: null, hrNoContact: true },
    { time: 12, predictionState: "CALIBRATING", probability: null, hrNoContact: true }
  ];
  const htmlLoose2 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: looseTelemetry, points: loosePoints2, live: true }));
  assert.ok(htmlLoose2.includes("Chờ tín hiệu: 4s"));

  // NORMAL with 1 sample -> (10s)
  const normalTelemetry = { ...baseTelemetry, prediction: { state: "NORMAL", probability: 0.3 } };
  const normalPoints1 = [{ time: 61, predictionState: "NORMAL", probability: 0.3 }];
  const htmlNormal1 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: normalTelemetry, points: normalPoints1, live: true }));
  assert.ok(htmlNormal1.includes("Bình thường"));
  assert.ok(htmlNormal1.includes("(10s)"));

  // NORMAL at 3rd second of 10s step -> (8s)
  const normalPoints3 = [
    { time: 60, predictionState: "CALIBRATING", probability: null },
    { time: 61, predictionState: "NORMAL", probability: 0.3 },
    { time: 62, predictionState: "NORMAL", probability: 0.3 },
    { time: 63, predictionState: "NORMAL", probability: 0.3 },
  ];
  const htmlNormal3 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: normalTelemetry, points: normalPoints3, live: true }));
  assert.ok(htmlNormal3.includes("(8s)"));

  // NORMAL with contact loss retains the last result and labels the grace timer explicitly.
  const looseNormalTelemetry = {
    ...normalTelemetry,
    signal_quality: { ...normalTelemetry.signal_quality, hr: { status: "unavailable", score: 0, reason: "no_contact" } }
  };
  const normalLoosePoints1 = [
    ...normalPoints3,
    { time: 64, predictionState: "NORMAL", probability: 0.3, hrNoContact: true, noContactSeconds: 1 }
  ];
  const htmlNormalLoose1 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: looseNormalTelemetry, points: normalLoosePoints1, live: true }));
  assert.ok(htmlNormalLoose1.includes("Bình thường"));
  assert.ok(htmlNormalLoose1.includes("Chờ tín hiệu: 5s"));

  const normalLoosePoints2 = [
    ...normalPoints3,
    { time: 64, predictionState: "NORMAL", probability: 0.3, hrNoContact: true, noContactSeconds: 1 },
    { time: 65, predictionState: "NORMAL", probability: 0.3, hrNoContact: true, noContactSeconds: 2 }
  ];
  const htmlNormalLoose2 = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: looseNormalTelemetry, points: normalLoosePoints2, live: true }));
  assert.ok(htmlNormalLoose2.includes("Chờ tín hiệu: 4s"));

  // ATTENTION uses the same explicit grace label.
  const attentionTelemetry = { ...baseTelemetry, prediction: { state: "ATTENTION", probability: 0.85 } };
  const looseAttentionTelemetry = {
    ...attentionTelemetry,
    signal_quality: { ...attentionTelemetry.signal_quality, hr: { status: "unavailable", score: 0, reason: "no_contact" } }
  };
  const attentionPoints = [
    { time: 60, predictionState: "CALIBRATING", probability: null },
    { time: 61, predictionState: "ATTENTION", probability: 0.85 },
    { time: 62, predictionState: "ATTENTION", probability: 0.85 },
    { time: 63, predictionState: "ATTENTION", probability: 0.85 },
    { time: 64, predictionState: "ATTENTION", probability: 0.85, hrNoContact: true, noContactSeconds: 1 }
  ];
  const htmlAttentionLoose = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: looseAttentionTelemetry, points: attentionPoints, live: true }));
  assert.ok(htmlAttentionLoose.includes("Căng thẳng"));
  assert.ok(htmlAttentionLoose.includes("Chờ tín hiệu: 5s"));

  // Contact lost > 5s from NORMAL/ATTENTION while still off wrist -> UNCERTAIN (never back to CALIBRATING 60s)
  const normalLoosePoints6 = [
    ...normalPoints3,
    ...Array.from({ length: 6 }, (_, i) => ({ time: 64 + i, predictionState: "NORMAL", probability: 0.3, hrNoContact: true, noContactSeconds: i + 1 }))
  ];
  const htmlNormalLooseExpired = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: looseNormalTelemetry, points: normalLoosePoints6, live: true }));
  assert.ok(htmlNormalLooseExpired.includes("Chưa xác định"));
  assert.ok(!htmlNormalLooseExpired.includes("Đang hiệu chuẩn"));
  assert.ok(!htmlNormalLooseExpired.includes("(60s)"));
});

test("updateTelemetryStream preserves 5s grace countdown when ATTENTION drops to CALIBRATING regardless of HR reason", () => {
  const makeTel = (sec, state, prob, reason = "ok") => ({
    device_id: "ESP-001", session_id: "S-1", timestamp_ms: sec * 1000,
    firmware_version: "0.4.7-rr-average-tracker", model_version: "wesad_lr_v1_folded", data_origin: "DEVICE",
    schema_version: "1.2", hr_bpm: reason === "ok" ? 84 : null, gsr: { raw: 1500, delta: 0 },
    movement: { score: 0.1, acceleration: { x: 0, y: 9.8, z: 0 }, angular_velocity: { x: 0, y: 0, z: 0 } },
    signal_quality: {
      method: "engineering-v2", window_ms: 8000,
      hr: { status: reason === "ok" ? "good" : "unavailable", score: reason === "ok" ? 0.9 : 0, reason },
      gsr: { status: "good", score: 0.9, reason: "ok" },
      acceleration: { status: "good", score: 0.9, reason: "ok" },
      rotation: { status: "good", score: 0.9, reason: "ok" },
    },
    prediction: { state, probability: prob }
  });

  let stream = null;
  stream = updateTelemetryStream(stream, makeTel(60, "CALIBRATING", null), 60000);
  stream = updateTelemetryStream(stream, makeTel(61, "ATTENTION", 0.85), 61000);
  stream = updateTelemetryStream(stream, makeTel(62, "ATTENTION", 0.85), 62000);
  stream = updateTelemetryStream(stream, makeTel(63, "ATTENTION", 0.85), 63000);

  // Immediately after ATTENTION, firmware emits CALIBRATING with reason = "warming_up" (not "no_contact")
  for (let i = 0; i < 5; i++) {
    const reason = i === 0 ? "warming_up" : i === 1 ? "weak_signal" : "no_contact";
    stream = updateTelemetryStream(stream, makeTel(64 + i, "CALIBRATING", null, reason), (64 + i) * 1000);
    const html = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: stream.telemetry, points: stream.points, live: true }));
    assert.ok(html.includes("Căng thẳng"), `second ${i + 1} should keep Căng thẳng`);
    assert.ok(html.includes(`Chờ tín hiệu: ${5 - i}s`), `second ${i + 1} should show explicit grace countdown, got: ${html}`);
  }

  // At 6th second (> 5s grace), resets to CALIBRATING (60s)
  stream = updateTelemetryStream(stream, makeTel(69, "CALIBRATING", null, "warming_up"), 69000);
  const htmlExpired = renderToStaticMarkup(React.createElement(PredictionPanel, { telemetry: stream.telemetry, points: stream.points, live: true }));
  assert.ok(htmlExpired.includes("Đang hiệu chuẩn"));
  assert.ok(htmlExpired.includes("(60s)"));
});

test("resetStreamAiWindow restarts 60s calibration without triggering 5s grace countdown and PredictionPanel renders Reset button", () => {
  const makeTel = (sec, state, prob) => ({
    device_id: "ESP-001", session_id: "S-1", timestamp_ms: sec * 1000,
    firmware_version: "0.4.7-rr-average-tracker", model_version: "wesad_lr_v1_folded", data_origin: "DEVICE",
    schema_version: "1.2", hr_bpm: 84, gsr: { raw: 1500, delta: 0 },
    movement: { score: 0.1, acceleration: { x: 0, y: 9.8, z: 0 }, angular_velocity: { x: 0, y: 0, z: 0 } },
    signal_quality: {
      method: "engineering-v2", window_ms: 8000,
      hr: { status: "good", score: 0.9, reason: "ok" },
      gsr: { status: "good", score: 0.9, reason: "ok" },
      acceleration: { status: "good", score: 0.9, reason: "ok" },
      rotation: { status: "good", score: 0.9, reason: "ok" },
    },
    prediction: { state, probability: prob }
  });

  let stream = null;
  stream = updateTelemetryStream(stream, makeTel(61, "ATTENTION", 0.85), 61000);
  stream = updateTelemetryStream(stream, makeTel(62, "ATTENTION", 0.85), 62000);

  // User clicks Reset dữ liệu AI
  stream = resetStreamAiWindow(stream);
  assert.equal(stream.telemetry.prediction.state, "CALIBRATING");
  assert.equal(stream.telemetry.prediction.probability, null);
  assert.equal(stream.points.length, 2); // keeps sensor curves
  const htmlResetImmediate = renderToStaticMarkup(React.createElement(PredictionPanel, {
    telemetry: stream.telemetry, points: stream.points, live: true, onResetAi: () => {},
  }));
  assert.ok(htmlResetImmediate.includes("Đang hiệu chuẩn"));
  assert.ok(htmlResetImmediate.includes("(60s)"));
  assert.ok(htmlResetImmediate.includes("Đo lại cửa sổ 60s"));
  assert.ok(!htmlResetImmediate.includes("disabled=\"\""));

  // One lingering in-flight pre-reset packet stays cleanly in CALIBRATING
  stream = updateTelemetryStream(stream, makeTel(63, "ATTENTION", 0.85), 63000);
  assert.equal(stream.telemetry.prediction.state, "CALIBRATING");

  // Next fresh CALIBRATING packets from ESP32 count down 60s -> 59s without 5s grace trap
  stream = updateTelemetryStream(stream, makeTel(64, "CALIBRATING", null), 64000);
  const htmlFresh1 = renderToStaticMarkup(React.createElement(PredictionPanel, {
    telemetry: stream.telemetry, points: stream.points, live: true, onResetAi: () => {},
  }));
  assert.ok(htmlFresh1.includes("Đang hiệu chuẩn"));
  assert.ok(htmlFresh1.includes("(60s)"));

  stream = updateTelemetryStream(stream, makeTel(65, "CALIBRATING", null), 65000);
  const htmlFresh2 = renderToStaticMarkup(React.createElement(PredictionPanel, {
    telemetry: stream.telemetry, points: stream.points, live: true, onResetAi: () => {},
  }));
  assert.ok(htmlFresh2.includes("Đang hiệu chuẩn"));
  assert.ok(htmlFresh2.includes("(59s)"));

  // Button is disabled when offline
  const htmlOffline = renderToStaticMarkup(React.createElement(PredictionPanel, {
    telemetry: stream.telemetry, points: stream.points, live: false, onResetAi: () => {},
  }));
  assert.ok(htmlOffline.includes("disabled"));
});

test("UNCERTAIN never morphs into CALIBRATING or triggers false 5s grace from older NORMAL points", () => {
  const makeTel = (sec, state, prob, reason = "ok") => ({
    device_id: "ESP-001", session_id: "S-1", timestamp_ms: sec * 1000,
    firmware_version: "0.4.7-rr-average-tracker", model_version: "wesad_lr_v1_folded", data_origin: "DEVICE",
    schema_version: "1.2", hr_bpm: reason === "ok" ? 76 : null, gsr: { raw: 2500, delta: 0 },
    movement: { score: 0.05, acceleration: { x: 0, y: 9.8, z: 0 }, angular_velocity: { x: 0, y: 0, z: 0 } },
    signal_quality: {
      method: "engineering-v2", window_ms: 8000,
      hr: { status: reason === "ok" ? "good" : "unavailable", score: reason === "ok" ? 0.9 : 0, reason },
      gsr: { status: "good", score: 0.9, reason: "ok" },
      acceleration: { status: "good", score: 0.9, reason: "ok" },
      rotation: { status: "good", score: 0.9, reason: "ok" },
    },
    prediction: { state, probability: prob },
  });

  // Old NORMAL packet in history followed by UNCERTAIN (device sitting on desk, not worn)
  let stream = null;
  stream = updateTelemetryStream(stream, makeTel(1, "NORMAL", 0.2, "no_contact"), 1000);
  for (let sec = 2; sec <= 12; sec++) {
    stream = updateTelemetryStream(stream, makeTel(sec, "UNCERTAIN", null, "no_contact"), sec * 1000);
    const html = renderToStaticMarkup(React.createElement(PredictionPanel, {
      telemetry: stream.telemetry, points: stream.points, live: true,
    }));
    assert.ok(html.includes("Chưa xác định"), `second ${sec} must display Chưa xác định, got: ${html}`);
    assert.ok(!html.includes("Đang hiệu chuẩn"), `second ${sec} must not morph UNCERTAIN to CALIBRATING`);
    assert.ok(!html.includes("(60s)"), `second ${sec} must not show 60s countdown during UNCERTAIN`);
  }

  // User finally puts strap on -> transitions cleanly to CALIBRATING (60s) without triggering 5s grace countdown
  stream = updateTelemetryStream(stream, makeTel(13, "CALIBRATING", null, "warming_up"), 13000);
  const htmlStart = renderToStaticMarkup(React.createElement(PredictionPanel, {
    telemetry: stream.telemetry, points: stream.points, live: true,
  }));
  assert.ok(htmlStart.includes("Đang hiệu chuẩn"));
  assert.ok(htmlStart.includes("(60s)"));
  assert.ok(!htmlStart.includes("|"), `fresh calibration after UNCERTAIN must not show grace countdown: ${htmlStart}`);
});

test("HR pulse lost > 15s with weak_signal still triggers 5s grace countdown during NORMAL", () => {
  const makeTel = (sec, state, hr, reason = "ok") => ({
    device_id: "ESP-001", session_id: "S-1", timestamp_ms: sec * 1000,
    firmware_version: "0.4.7-rr-average-tracker", model_version: "wesad_lr_v1_folded", data_origin: "DEVICE",
    schema_version: "1.2", hr_bpm: hr, gsr: { raw: 1700, delta: 0 },
    movement: { score: 0.05, acceleration: { x: 0, y: 9.8, z: 0 }, angular_velocity: { x: 0, y: 0, z: 0 } },
    signal_quality: {
      method: "engineering-v2", window_ms: 8000,
      hr: { status: hr != null ? "good" : "unavailable", score: hr != null ? 0.9 : 0, reason },
      gsr: { status: "good", score: 0.9, reason: "ok" },
      acceleration: { status: "good", score: 0.9, reason: "ok" },
      rotation: { status: "good", score: 0.9, reason: "ok" },
    },
    prediction: { state, probability: state === "NORMAL" ? 0.25 : null },
  });

  let stream = null;
  stream = updateTelemetryStream(stream, makeTel(60, "CALIBRATING", 78), 60000);
  stream = updateTelemetryStream(stream, makeTel(61, "NORMAL", 78), 61000);
  stream = updateTelemetryStream(stream, makeTel(62, "NORMAL", 78), 62000);

  // 15 seconds of missing HR with weak_signal (yellow dashed forecast active -> no 5s grace yet)
  for (let i = 1; i <= 15; i++) {
    stream = updateTelemetryStream(stream, makeTel(62 + i, "NORMAL", null, "weak_signal"), (62 + i) * 1000);
    const html = renderToStaticMarkup(React.createElement(PredictionPanel, {
      telemetry: stream.telemetry, points: stream.points, live: true,
    }));
    assert.ok(!html.includes("|"), `second ${i} (<= 15s) should not show 5s grace yet: ${html}`);
  }

  // Seconds 16..20 (> 15s without HR pulse): MUST show 5s -> 1s grace countdown even though reason is weak_signal
  for (let g = 1; g <= 5; g++) {
    const sec = 62 + 15 + g;
    stream = updateTelemetryStream(stream, makeTel(sec, "NORMAL", null, "weak_signal"), sec * 1000);
    const html = renderToStaticMarkup(React.createElement(PredictionPanel, {
      telemetry: stream.telemetry, points: stream.points, live: true,
    }));
    assert.ok(html.includes("Bình thường"), `grace ${g} should keep Bình thường`);
    assert.ok(html.includes(`Chờ tín hiệu: ${6 - g}s`), `grace ${g} should show explicit grace countdown, got: ${html}`);
  }
});

test("sidebar navigation retains monitoring, metadata and controls while reports use backend history", async () => {
  const { JSDOM } = await import("jsdom");
  const { createRoot } = await import("react-dom/client");
  const { act } = React;
  const dom = new JSDOM('<div id="root"></div>', { url: "http://localhost:5173/#devices" });
  const saved = new Map();
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document,
    HTMLElement: dom.window.HTMLElement, IS_REACT_ACT_ENVIRONMENT: true })) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
  }
  const fetchBefore = globalThis.fetch;
  let disconnected = 0, selected;
  const telemetry = { device_id: "ESP-001", session_id: "AUTO-abc123", timestamp_ms: 12000, data_origin: "DEVICE",
    schema_version: "1.0", firmware_version: "0.4.7-tracker", model_version: "none", hr_bpm: null,
    gsr: { raw: null, delta: null }, movement: { score: null }, signal_quality: { ppg: 0, gsr: 0, imu: 0 },
    prediction: { probability: null, state: "UNCERTAIN" } };
  globalThis[workspaceFixture] = { mounts: 0, unmounts: 0, snapshot: { telemetry, points: [],
    deviceIds: ["ESP-001", "ESP-002"], selectedDeviceId: "ESP-001", connectionStatus: "live",
    monitoring: true, connectionTimedOut: false, setSelectedDeviceId: value => { selected = value; },
    connectDevice() {}, disconnectDevice() { disconnected++; } } };
  globalThis.fetch = async url => {
    const page = Number(url.searchParams.get("page"));
    const items = Array.from({ length: 12 }, (_, i) => event(i + 1, i + 1, { record_count: 2 }))
      .slice((page - 1) * 10, page * 10);
    return { ok: true, status: 200, json: async () => ({ items, total: 12, page, page_size: 10 }) };
  };
  const container = dom.window.document.getElementById("root");
  const root = createRoot(container);
  try {
    await act(async () => root.render(React.createElement(Dashboard)));
    assert.equal(container.querySelectorAll(".sensor-panel").length, 4);
    assert.equal(container.querySelectorAll(".sidebar-brand img").length, 1);
    assert.equal(container.querySelectorAll(".sidebar-device-info dl > div").length, 3);
    assert.ok(container.querySelector(".sidebar-device-info .sidebar-footnote"));
    assert.equal(container.querySelector('[aria-label="Xem đối tượng thu thập"]'),null);
    assert.equal(container.querySelector('[aria-label="Gán nhãn dữ liệu đã thu"]'),null);
    await act(async () => container.querySelector(".sidebar-toggle").click());
    assert.equal(container.querySelector(".workspace-shell").dataset.sidebarCollapsed, "true");
    assert.equal(container.querySelector(".sidebar-toggle").getAttribute("aria-expanded"), "false");
    assert.equal(container.querySelector(".sidebar-brand img").getAttribute("src"), "/brand/asd-ease-mark.svg");
    assert.equal(container.querySelectorAll(".sensor-panel").length, 4);
    assert.equal(globalThis[workspaceFixture].mounts, 1);
    assert.equal(globalThis[workspaceFixture].unmounts, 0);
    await act(async () => container.querySelector(".sidebar-toggle").click());
    assert.equal(container.querySelector(".workspace-shell").dataset.sidebarCollapsed, "false");
    assert.ok(container.querySelector(".header-session").textContent.includes("abc123"));
    await act(async () => {
      container.querySelector('a[href="#reports"]').click();
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    assert.equal(container.querySelectorAll(".sensor-panel").length, 0);
    assert.ok(container.querySelector(".ai-reports"));
    assert.ok(container.querySelector(".report-table-card").textContent.includes("Căng thẳng"));
    assert.equal(container.querySelectorAll(".report-table-card tbody tr").length, 10);
    const pageButtons = () => [...container.querySelectorAll(".report-pagination button")];
    await act(async () => { pageButtons()[1].click(); await new Promise(resolve => setTimeout(resolve, 0)); });
    assert.equal(container.querySelectorAll(".report-table-card tbody tr").length, 2);
    assert.ok(container.querySelector(".report-pagination").textContent.includes("Trang 2 / 2"));
    assert.equal(pageButtons()[1].disabled, true);
    await act(async () => { pageButtons()[0].click(); await new Promise(resolve => setTimeout(resolve, 0)); });
    assert.equal(container.querySelectorAll(".report-table-card tbody tr").length, 10);
    assert.equal(globalThis[workspaceFixture].mounts, 1);
    assert.equal(globalThis[workspaceFixture].unmounts, 0);
    const links = [...container.querySelectorAll('.sidebar-nav a')];
    assert.deepEqual(links.map(link => link.getAttribute('href')), ['#devices', '#reports', '#guide']);
    await act(async () => {
      container.querySelector('a[href="#guide"]').click();
    });
    const guideDeadline = Date.now() + 3000;
    while (!container.querySelector('.setup-guide') && Date.now() < guideDeadline) {
      await act(async () => { await new Promise(resolve => setTimeout(resolve, 20)); });
    }
    assert.ok(container.querySelector('.setup-guide'));
    assert.equal(container.querySelector('a[href="#guide"]').getAttribute('aria-current'), 'page');
    assert.ok(container.querySelector('.guide-workspace'));
    assert.equal(globalThis[workspaceFixture].mounts, 1, 'guide navigation keeps the monitoring hook mounted');
    assert.equal(globalThis[workspaceFixture].unmounts, 0);
    await act(async () => {
      container.querySelector('a[href="#devices"]').click();
      await new Promise(resolve => setTimeout(resolve, 0));
    });
    assert.equal(container.querySelectorAll(".sensor-panel").length, 4);
    globalThis[workspaceFixture].snapshot.telemetry = { ...telemetry, model_version: "model-v1",
      prediction: { state: "ATTENTION", probability: .8 } };
    await act(async () => root.render(React.createElement(Dashboard)));
    assert.equal(container.querySelector(".prediction-alert-summary"), null);
    assert.equal(container.querySelector(".prediction-period").textContent, "1 giây");
    await act(async () => container.querySelector(".prediction-details-button").click());
    assert.ok(container.querySelector(".report-history-card"));
    await act(async () => container.querySelector('a[href="#devices"]').click());
    const select = container.querySelector("select");
    await act(async () => { select.value = "ESP-002"; select.dispatchEvent(new dom.window.Event("change", { bubbles: true })); });
    assert.equal(selected, "ESP-002");
    await act(async () => container.querySelector(".device-connect-button").click());
    assert.equal(disconnected, 1);
    assert.equal(globalThis[workspaceFixture].mounts, 1);
  } finally {
    await act(async () => root.unmount());
    dom.window.close();
    globalThis.fetch = fetchBefore;
    delete globalThis[workspaceFixture];
    for (const [key, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  }
});
