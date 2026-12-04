import assert from 'node:assert/strict';
import {before,after,test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';
let server,parseTelemetry,computeCountdown,computeLiveStressEvaluation,updateTelemetryStream;
before(async()=>{
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({parseTelemetry}=await server.ssrLoadModule('/src/utils/parseTelemetry.ts'));
  ({computeCountdown}=await server.ssrLoadModule('/src/components/PredictionPanel.tsx'));
  ({computeLiveStressEvaluation}=await server.ssrLoadModule('/src/utils/stressTier.ts'));
  ({updateTelemetryStream}=await server.ssrLoadModule('/src/utils/telemetryStream.ts'));
});
after(async()=>{await server?.close();});
function frame(){return {
  schema_version:'1.3',device_id:'SYN-UNIT',session_id:null,data_origin:'SYNTHETIC',timestamp_ms:72000,
  firmware_version:'unit-shared',model_version:'shared_stress_all15_wesad_refit_v1',
  hr_bpm:null,gsr:{raw:1800,delta:null},movement:{score:null,acceleration:null,angular_velocity:null},
  signal_quality:{method:'engineering-v2',window_ms:8000,hr:{score:0,reason:'no_contact'},
    gsr:{score:.7,reason:'ok'},acceleration:{score:null,reason:'unavailable'},rotation:{score:null,reason:'unavailable'}},
  prediction:{state:'ATTENTION',probability:.7},
  inference:{sequence:2,evaluated_at_boot_ms:70000,nominal_window_ms:60000,
    feature_version:'shared-stress-1hz-v1',policy_version:'shared-model-v1',raw_probability:.7,calibrated_probability:null,
    reason_code:'PARTIAL_EVIDENCE',lifecycle:{version:1,window_seconds:60,next_inference_ms:8000,
      observed_at_boot_ms:72000,window_end_boot_ms:70000,tier:'MODERATE'}}};}
test('linear explanation is optional, bounded and tied to the unchanged raw probability',()=>{
  const packet=frame();
  packet.inference.explanation={version:1,method:'lr-logit-v1',bias:Math.log(.7/.3)-2,
    hr:3,gsr:-2,motion:1,availability:0};
  let parsed=parseTelemetry(JSON.stringify(packet));
  assert.ok(parsed);
  assert.equal(parsed.prediction.probability,.7);
  for(const patch of [{hr:true},{hr:'3'},{hr:1e7},{hr:0},{method:'unknown'},{diagnosis:'stress'}]){
    const bad=structuredClone(packet);
    Object.assign(bad.inference.explanation,patch);
    assert.equal(parseTelemetry(JSON.stringify(bad)),null);
  }
  packet.inference.explanation=null;assert.ok(parseTelemetry(JSON.stringify(packet)));
  delete packet.inference.explanation;assert.ok(parseTelemetry(JSON.stringify(packet)));
});
test('legacy lifecycle v1 remains readable without client-invented recalibration',()=>{
  const packet=parseTelemetry(JSON.stringify(frame()));assert.ok(packet);
  assert.deepEqual(computeCountdown(packet,[],true,true),{countdown:8,graceCountdown:null,effectiveState:'ATTENTION'});
  const stream=updateTelemetryStream(null,packet,123);
  assert.equal(stream.points[0].calibValidSeconds,undefined);
  assert.equal(computeLiveStressEvaluation(packet,[],true,true).tier,'MODERATE');
});
test('warmup uses firmware progress and rejects mismatched versions or future window',()=>{
  const packet=frame();packet.prediction={state:'CALIBRATING',probability:null};
  packet.inference.sequence=0;packet.inference.raw_probability=null;
  packet.inference.lifecycle={version:1,window_seconds:18,next_inference_ms:42000,observed_at_boot_ms:18000,window_end_boot_ms:0,tier:'NONE'};
  packet.inference.evaluated_at_boot_ms=0;
  const parsed=parseTelemetry(JSON.stringify(packet));assert.ok(parsed);
  assert.equal(computeCountdown(parsed,[],true,true).countdown,42);
  packet.inference.policy_version='edge-policy-v1';assert.equal(parseTelemetry(JSON.stringify(packet)),null);
  packet.inference.policy_version='shared-model-v1';packet.inference.lifecycle.window_end_boot_ms=19000;
  assert.equal(parseTelemetry(JSON.stringify(packet)),null);
});

test('wear lifecycle v2 reports the actual grace countdown without restarting 60s',()=>{
  const packet=frame();packet.inference.lifecycle={...packet.inference.lifecycle,version:2,grace_remaining_ms:5200};
  let parsed=parseTelemetry(JSON.stringify(packet));assert.ok(parsed);
  assert.deepEqual(computeCountdown(parsed,[],true,true),{countdown:null,graceCountdown:5,effectiveState:'ATTENTION'});
  packet.inference.lifecycle.grace_remaining_ms=1800;
  parsed=parseTelemetry(JSON.stringify(packet));assert.equal(computeCountdown(parsed,[],true,true).graceCountdown,2);
  packet.inference.lifecycle.grace_remaining_ms=0;
  parsed=parseTelemetry(JSON.stringify(packet));assert.equal(computeCountdown(parsed,[],true,true).countdown,8);
  packet.inference.lifecycle.grace_remaining_ms=5201;assert.equal(parseTelemetry(JSON.stringify(packet)),null);
  packet.inference.lifecycle.grace_remaining_ms=true;assert.equal(parseTelemetry(JSON.stringify(packet)),null);
  packet.inference.lifecycle.grace_remaining_ms=1.5;assert.equal(parseTelemetry(JSON.stringify(packet)),null);
  delete packet.inference.lifecycle.grace_remaining_ms;assert.equal(parseTelemetry(JSON.stringify(packet)),null);
});

test('unworn v2 has no probability/countdown, while contact loss does not restart warmup',()=>{
  const packet=frame();packet.prediction={state:'UNCERTAIN',probability:null};
  packet.inference={...packet.inference,sequence:0,evaluated_at_boot_ms:0,raw_probability:null,
    lifecycle:{version:2,window_seconds:0,next_inference_ms:0,observed_at_boot_ms:72000,window_end_boot_ms:0,tier:'NONE',grace_remaining_ms:0}};
  let parsed=parseTelemetry(JSON.stringify(packet));assert.ok(parsed);
  assert.deepEqual(computeCountdown(parsed,[],true,true),{countdown:null,graceCountdown:null,effectiveState:'UNCERTAIN'});
  packet.prediction.state='CALIBRATING';packet.inference.lifecycle.window_seconds=25;
  packet.inference.lifecycle.next_inference_ms=35000;packet.inference.lifecycle.grace_remaining_ms=3200;
  parsed=parseTelemetry(JSON.stringify(packet));assert.ok(parsed);
  assert.deepEqual(computeCountdown(parsed,[],true,true),{countdown:null,graceCountdown:4,effectiveState:'CALIBRATING'});
  packet.inference.lifecycle.grace_remaining_ms=0;
  parsed=parseTelemetry(JSON.stringify(packet));assert.equal(computeCountdown(parsed,[],true,true).countdown,35);
});
