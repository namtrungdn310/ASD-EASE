import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

let server, DataLabelModal;

before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
    logLevel: "silent",
  });
  ({ DataLabelModal } = await server.ssrLoadModule("/src/components/DataLabelModal.tsx"));
});

after(async () => {
  await server?.close();
});

test("DataLabelModal renders batch badge, previous batch, cumulative samples and clean Stress/No stress options", () => {
  const html = renderToStaticMarkup(
    React.createElement(DataLabelModal, {
      capture: {
        capturePolicy: 'post-initial-calibration-v1',
        deviceId: "ESP32-001",
        sessionId: "AUTO-1",
        durationSeconds: 75,
        samples: Array.from({ length: 75 }, (_, i) => ({
          timestamp_ms: (61 + i) * 1000,
          hr_bpm: 82,
          gsr_raw: 1800,
          gsr_delta: null,
          ax: 0,
          ay: 0,
          az: 9.8,
          gx: 0.1,
          gy: 0,
          gz: -0.1,
        })),
      },
      initialSummary: {
        completed_batches: 2,
        next_batch_number: 3,
        total_samples_before: 120,
        last_subject_id: "REAL_P02",
        known_subject_ids: ["REAL_P02", "REAL_P01"],
        previous_batch: {
          batch_number: 2,
          duration_seconds: 65,
          sample_count: 65,
          label: 1,
          subject_id: "REAL_P02",
          context: "stress_mild",
        },
      },
      initialSubjects:{groups:[{group_id:'individual',name:'Cá nhân',kind:'individual',prefix:'REAL_P',padding:2,
        subject_ids:['REAL_P01','REAL_P02','REAL_P03'],next_subject_id:'REAL_P04'}]},
      onClose: () => {},
    }),
  );
  assert.ok(html.includes("Gán nhãn dữ liệu vừa thu"));
  assert.ok(!html.includes('Dữ liệu sau hiệu chuẩn 60 giây đầu'));
  assert.ok(html.includes("Đợt 1"));
  assert.ok(html.includes("1 phút 15 giây"));
  assert.ok(html.includes("75 gói"));
  assert.ok(html.includes("Lượt đã lưu gần nhất"));
  assert.ok(html.includes("1 phút 5 giây · 65 gói"));
  assert.ok(html.includes("120 gói"));
  assert.ok(html.includes('No stress hết'));
  assert.ok(html.includes('Stress hết'));
  assert.ok(html.includes("Ngữ cảnh"));
  assert.ok(html.includes("Ngồi yên / thư giãn"));
  assert.ok(html.includes("Vận động bình thường"));
  assert.ok(html.includes("Người đeo"));
  assert.ok(!html.includes("53 đối tượng"));
  assert.ok(html.includes("REAL_P01"));
  assert.ok(html.includes("REAL_P02"));
  assert.ok(html.includes("REAL_P03"));
  assert.ok(html.includes("REAL_P04"));
  assert.ok(!html.includes("THCS_HO_NGHINH_001"));
  assert.ok(!html.includes("THCS_HO_NGHINH_050"));
  assert.ok(!html.includes('capture-subject-input'));
  assert.ok(!html.includes("Không stress"));
  assert.ok(html.includes("Lưu dữ liệu"));
  assert.ok(html.includes("Bỏ qua"));
});

test("DataLabelModal previewOnly has no invented people and disables saving offline", () => {
  const html = renderToStaticMarkup(
    React.createElement(DataLabelModal, {
      capture: {
        deviceId: "ESP32-001",
        sessionId: "PREVIEW-OFFLINE",
        durationSeconds: 0,
        samples: [],
      },
      previewOnly: true,
      onClose: () => {},
    }),
  );
  assert.ok(html.includes("Xem trước"));
  assert.ok(!html.includes('capture-label-select'));
  assert.ok(!html.includes("53 đối tượng"));
  assert.ok(!html.includes("THCS_HO_NGHINH_001"));
  assert.ok(!html.includes("THCS_HO_NGHINH_050"));
  assert.ok(html.includes('value=""'));
  assert.ok(html.includes("Đóng"));
  assert.match(html, /class="capture-btn-primary"[^>]*disabled/);
});

test('label badge uses the connection-local number, regardless of persisted batch IDs or history totals',()=>{
  const html=renderToStaticMarkup(React.createElement(DataLabelModal,{
    capture:{captureId:'RUN-11',displayBatchNumber:1,deviceId:'ESP32-001',sessionId:null,durationSeconds:60,samples:[]},
    initialSummary:{next_batch_number:12,known_subject_ids:[],last_subject_id:null,total_samples_before:0},
    onClose:()=>{},
  }));
  assert.ok(html.includes('Đợt 1'));
  assert.ok(!html.includes('Đợt 11'));
  assert.ok(!html.includes('Đợt 12'));
});

test('later completed captures display the next local number without reading a global next batch',()=>{
  const html=renderToStaticMarkup(React.createElement(DataLabelModal,{
    capture:{captureId:'RUN-12',displayBatchNumber:2,deviceId:'ESP32-001',sessionId:null,durationSeconds:60,samples:[]},
    initialSummary:{next_batch_number:99,known_subject_ids:[],last_subject_id:null,total_samples_before:0},
    onClose:()=>{},
  }));
  assert.ok(html.includes('Đợt 2'));
  assert.ok(!html.includes('Đợt 99'));
});
