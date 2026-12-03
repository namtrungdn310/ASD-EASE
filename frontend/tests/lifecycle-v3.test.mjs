import assert from 'node:assert/strict';
import {before,after,test} from 'node:test';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createServer} from 'vite';
let server,parseTelemetry,computeCountdown,anchorCountdown,PredictionPanel,resetStreamAiWindow,updateTelemetryStream,forecastHeartRate,evaluateStressTierTransition,DataLabelModal;
before(async()=>{
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),server:{middlewareMode:true,hmr:false,ws:false},appType:'custom',logLevel:'silent'});
  ({parseTelemetry}=await server.ssrLoadModule('/src/utils/parseTelemetry.ts'));
  ({computeCountdown,anchorCountdown,PredictionPanel}=await server.ssrLoadModule('/src/components/PredictionPanel.tsx'));
  ({resetStreamAiWindow,updateTelemetryStream}=await server.ssrLoadModule('/src/utils/telemetryStream.ts'));
  ({forecastHeartRate}=await server.ssrLoadModule('/src/utils/heartRateDisplay.ts'));
  ({evaluateStressTierTransition}=await server.ssrLoadModule('/src/utils/stressTier.ts'));
  ({DataLabelModal}=await server.ssrLoadModule('/src/components/DataLabelModal.tsx'));
});
after(async()=>{await server?.close();});
function packet(){return {
  schema_version:'1.3',device_id:'UNIT-DEVICE',session_id:'SESSION-ONE',timestamp_ms:72000,data_origin:'DEVICE',hr_bpm:null,
  firmware_version:'0.5.2-shared32-rr',model_version:'shared_stress_all15_wesad_refit_v1',
  gsr:{raw:1800,delta:null},movement:{score:null,acceleration:null,angular_velocity:null},
  signal_quality:{method:'engineering-v2',window_ms:8000,hr:{score:.2,reason:'weak_signal'},gsr:{score:1,reason:'ok'},acceleration:{score:null,reason:'unavailable'},rotation:{score:null,reason:'unavailable'}},
  prediction:{state:'NORMAL',probability:.47},inference:{sequence:1,evaluated_at_boot_ms:70000,nominal_window_ms:60000,
    feature_version:'shared-stress-1hz-v1',policy_version:'shared-alert-v2',raw_probability:.47,calibrated_probability:null,reason_code:'PARTIAL_EVIDENCE',
    lifecycle:{version:3,window_seconds:60,next_inference_ms:8000,observed_at_boot_ms:72000,window_end_boot_ms:70000,tier:'NONE',grace_remaining_ms:0,
      measurement_id:'1',measurement_state:'READY',reset_reason:'BOOT',window_start_boot_ms:10000,hr_measured_at_boot_ms:null,probability_ppm:470000,model_class:1}}
};}
test('canonical boundaries match the contract; research class one is still NORMAL at 47%',()=>{
  const contract=JSON.parse(readFileSync(new URL('../../docs/contracts/alert_policy_v2.json',import.meta.url),'utf8'));
  for(const [previous,p,expected]of contract.cases)assert.equal(evaluateStressTierTransition(previous,'ATTENTION',p),expected);
  const p=packet();assert.ok(parseTelemetry(JSON.stringify(p)));
  const html=renderToStaticMarkup(React.createElement(PredictionPanel,{telemetry:p,points:[],live:true}));
  assert.ok(html.includes('Bình thường'));assert.ok(html.includes('00:10 – 01:10'));
  assert.ok(!html.includes('Mức vừa'));
});
test('actual C++ lifecycle packets decode without editing their values for the frontend',()=>{
  const packets=JSON.parse(readFileSync(new URL('../../docs/contracts/lifecycle_v3_examples.json',import.meta.url),'utf8'));
  assert.equal(packets.length,2);for(const p of packets)assert.ok(parseTelemetry(JSON.stringify(p)));
  assert.equal(packets[1].prediction.state,'NORMAL');assert.equal(packets[1].inference.lifecycle.model_class,1);
});
test('selected LR packet keeps its model metadata and tier; model changes reset the chart stream',()=>{
  const selected=JSON.parse(readFileSync(new URL('../../docs/contracts/lifecycle_v3_selected_example.json',import.meta.url),'utf8'))[0];
  const p=parseTelemetry(JSON.stringify(selected));assert.ok(p);
  assert.equal(p.model_version,'shared_lr_all15_wesad_v2');
  const before={...p,model_version:'shared_stress_all15_wesad_refit_v1',timestamp_ms:p.timestamp_ms-1000};
  const old=updateTelemetryStream(null,before,100);
  const next=updateTelemetryStream(old,p,200);assert.equal(next.points.length,1);
  assert.equal(next.telemetry.inference.policy_version,'shared-alert-v2');
});
test('strict v3 timeline, state, precision and version never degrade to legacy decoding',()=>{
  const cases=[p=>p.inference.lifecycle.version='3',p=>p.inference.lifecycle.window_seconds=0,
    p=>p.inference.lifecycle.window_start_boot_ms=20000,p=>p.prediction.probability=.9,
    p=>p.inference.lifecycle.tier='HIGH',p=>p.inference.policy_version='shared-model-v1',
    p=>p.signal_quality.hr={score:0,reason:'no_contact'}];
  for(const mutate of cases){const p=packet();mutate(p);assert.equal(parseTelemetry(JSON.stringify(p)),null);}
});
test('countdowns expire to unknown without predicting; jitter cannot increase a deadline',()=>{
  const p=packet();p.inference.lifecycle.measurement_state='GRACE';p.inference.lifecycle.grace_remaining_ms=5200;
  assert.equal(computeCountdown(p,[],true,true,4200).graceCountdown,1);
  assert.deepEqual(computeCountdown(p,[],true,true,5200),{countdown:null,graceCountdown:null,effectiveState:'UNCERTAIN'});
  let anchor=anchorCountdown(null,p,1000);assert.equal(anchor.deadline,6200);
  p.inference.lifecycle.grace_remaining_ms=5000;anchor=anchorCountdown(anchor,p,1600);assert.equal(anchor.deadline,6200);
  p.inference.lifecycle.measurement_state='READY';p.inference.lifecycle.grace_remaining_ms=0;
  assert.equal(anchorCountdown(anchor,p,2000).deadline,10000);
});
test('reset rejects old measurement, accepts new one and cannot trap a reboot in an old reset barrier',()=>{
  let p=packet();let stream=resetStreamAiWindow(updateTelemetryStream(null,p,100));
  assert.equal(stream.telemetry.inference.lifecycle.tier,'NONE');assert.equal(stream.telemetry.prediction.probability,null);
  assert.equal(updateTelemetryStream(stream,{...p,timestamp_ms:73000},101),stream);
  const next=structuredClone(p);next.inference.lifecycle.measurement_id='2';next.timestamp_ms=74000;
  stream=updateTelemetryStream(stream,next,102);assert.equal(stream.points.length,1);
  const old={...p,timestamp_ms:75000};assert.equal(updateTelemetryStream(stream,old,103),stream);
  stream=resetStreamAiWindow(stream);p={...p,session_id:'NEW-BOOT-SESSION',timestamp_ms:1000};
  assert.notEqual(updateTelemetryStream(stream,p,104),stream);
});
test('HR15s age is based on actual beat time, not repeated fresh telemetry',()=>{
  const points=[{time:63,hr:75,hrMeasuredAtSeconds:60},{time:70,hr:null}];
  assert.equal(forecastHeartRate(points,75).ageSeconds,15);
  assert.equal(forecastHeartRate(points,75.001),null);
});
test('modern HIGH uses matching backend confirmation, while changing tier does not restart warmup',()=>{
  const p=packet();p.prediction={state:'ATTENTION',probability:.87};p.inference.lifecycle.tier='HIGH';p.inference.lifecycle.probability_ppm=870000;
  const tracker={device_id:p.device_id,session_id:p.session_id,measurement_id:'1',high_hold_seconds:10,hold_threshold_seconds:10,fresh:true,confirmation_pending:true,
    model_version:p.model_version,feature_version:p.inference.feature_version,policy_version:p.inference.policy_version};
  const html=renderToStaticMarkup(React.createElement(PredictionPanel,{telemetry:p,points:[],live:true,alertTracker:tracker}));
  assert.ok(html.includes('Mức cao'));assert.ok(html.includes('Chờ kết quả AI tiếp theo xác nhận'));
  assert.ok(!html.includes('Đang hiệu chuẩn'));
  const stale=renderToStaticMarkup(React.createElement(PredictionPanel,{telemetry:p,points:[],live:true,
    alertTracker:{...tracker,model_version:'ANOTHER-MODEL'}}));
  assert.ok(stale.includes('Đang đồng bộ'));
});
test('a late save and summary for capture A cannot set capture B label or close B',async()=>{
  const {JSDOM}=await import('jsdom');const {createRoot}=await import('react-dom/client');
  const dom=new JSDOM('<div id="root"></div>',{url:'http://localhost:5173'});const saved=new Map();
  for(const [key,value]of Object.entries({window:dom.window,document:dom.window.document,navigator:dom.window.navigator,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})){
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));Object.defineProperty(globalThis,key,{value,writable:true,configurable:true});}
  let root,releaseSave,closed=0;
  const summary=async()=>({known_subject_ids:['PERSON-A','PERSON-B'],last_subject_id:'PERSON-A',previous_batch:null,next_batch_number:1,total_samples_before:0});
  const capture=id=>({captureId:id,wearerSubjectId:id==='A'?'PERSON-A':'PERSON-B',deviceId:'UNIT-DEVICE',sessionId:null,durationSeconds:60,samples:[{timestamp_ms:0}]});
  const props={onClose:()=>closed++,onLoadSummary:summary,onSave:()=>new Promise(resolve=>releaseSave=resolve)};
  try{root=createRoot(dom.window.document.getElementById('root'));
    await React.act(async()=>root.render(React.createElement(DataLabelModal,{...props,capture:capture('A')})));
    const select=dom.window.document.getElementById('capture-label-select');
    await React.act(async()=>{select.value='1';select.dispatchEvent(new dom.window.Event('change',{bubbles:true}));});
    await React.act(async()=>dom.window.document.querySelector('.capture-btn-primary').click());assert.ok(releaseSave);
    await React.act(async()=>root.render(React.createElement(DataLabelModal,{...props,capture:capture('B')})));
    assert.equal(dom.window.document.getElementById('capture-label-select').value,'');
    assert.equal(dom.window.document.getElementById('capture-subject-input').value,'PERSON-B');
    await React.act(async()=>releaseSave({subject_id:'PERSON-A',window_count:1,sample_count:60}));
    assert.equal(closed,0);assert.ok(!dom.window.document.body.textContent.includes('Đã lưu Đợt'));
  }finally{if(root)await React.act(async()=>root.unmount());for(const[key,descriptor]of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}dom.window.close();}
});
