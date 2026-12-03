import assert from 'node:assert/strict';
import {before,after,afterEach,test} from 'node:test';
import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import {JSDOM} from 'jsdom';
import {createServer} from 'vite';
import react from '@vitejs/plugin-react';
import {fileURLToPath} from 'node:url';

let server,useDatasetCapture,current;
before(async()=>{
  server=await createServer({configFile:false,root:fileURLToPath(new URL('../',import.meta.url)),plugins:[react()],
    server:{middlewareMode:true,hmr:false,ws:false},appType:'custom'});
  ({useDatasetCapture}=await server.ssrLoadModule('/src/hooks/useDatasetCapture.ts'));
});
afterEach(async()=>{await current?.dispose();current=null;});
after(async()=>{await server?.close();});

function telemetry(device='ESP-1'){
  return {device_id:device,data_origin:'DEVICE',session_id:'SESSION-'+device,
    firmware_version:'0.5.3-shared32-rr',model_version:'shared_lr_all15_wesad_v2',
    inference:{lifecycle:{version:3,measurement_id:'2'}}};
}
function run(id,state='OPEN',device='ESP-1',extra={}){
  return {capture_id:id,state,batch_number:2,...telemetry(device),measurement_id:'2',samples:[],duration_seconds:60,
    capture_policy:'post-initial-calibration-v1',sample_count:10,...extra};
}
async function mount(items,{strict=false}={}){
  const dom=new JSDOM('<div id="root"></div>',{url:'http://localhost:5173'});
  const nativeSet=globalThis.setTimeout,nativeClear=globalThis.clearTimeout;
  const timers=new Map(),calls=[],backend={items,delayDetail:null};let latest;
  let input=telemetry(),monitoring=true;
  const globals={window:dom.window,document:dom.window.document,navigator:dom.window.navigator,
    HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true,
    setTimeout:(callback,delay,...args)=>{
      if(delay!==3000)return nativeSet(callback,delay,...args);
      const id={};timers.set(id,callback);return id;
    },
    clearTimeout:id=>{if(!timers.delete(id))nativeClear(id);},
    fetch:async(url,options={})=>{
      const path=new URL(url,'http://localhost').pathname;
      calls.push({path,method:options.method??'GET'});
      const suffix=path.split('/dataset/captures')[1];let value;
      if(suffix==='/pending')value={items:structuredClone(backend.items),capacity_reached:false};
      else if(suffix.endsWith('/dismiss')){
        const id=suffix.split('/')[1];backend.items=backend.items.map(r=>r.capture_id===id?{...r,state:'PENDING_REVIEW'}:r);value={dismissed:true};
      }else if(suffix.endsWith('/close')){
        const id=suffix.split('/')[1];backend.items=backend.items.map(r=>r.capture_id===id?{...r,state:'READY'}:r);value={};
      }else{
        const id=decodeURIComponent(suffix.slice(1));
        value=structuredClone(backend.items.find(r=>r.capture_id===id));assert.ok(value,'known capture');
        if(backend.delayDetail)await backend.delayDetail(id);
      }
      return {ok:true,status:200,json:async()=>value};
    }};
  const saved=new Map();for(const[key,value]of Object.entries(globals)){
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,writable:true,configurable:true});
  }
  const root=createRoot(dom.window.document.getElementById('root'));
  function Probe(){latest=useDatasetCapture(input,monitoring);return null;}
  const render=()=>root.render(strict?React.createElement(React.StrictMode,null,React.createElement(Probe)):React.createElement(Probe));
  current={backend,calls,view:()=>latest,
    async render(next=input,watch=monitoring){input=next;monitoring=watch;await act(async()=>render());},
    async poll(){const entry=timers.entries().next().value;assert.ok(entry,'poll scheduled');timers.delete(entry[0]);await act(async()=>entry[1]());},
    async dispose(){try{await act(async()=>root.unmount());}finally{
      for(const[key,descriptor]of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}
      dom.window.close();
    }}};
  await act(async()=>render());return current;
}

test('connect/F5 ignores old READY backlog without closing, labeling or deleting it, including StrictMode',async()=>{
  const h=await mount([run('OLD','READY','ESP-1',{duration_seconds:6366.219,firmware_version:'0.5.0'}),run('CURRENT')],{strict:true});
  await h.poll();assert.equal(h.view().pendingCapture,null);
  assert.ok(h.calls.every(c=>c.path.endsWith('/pending')&&c.method==='GET'));
  assert.equal(h.backend.items[0].state,'READY');
});

test('a current OPEN run becoming READY prompts once even with old READY runs ahead of it',async()=>{
  const h=await mount([run('OLD','READY'),run('PREVIOUS-MODEL','OPEN','ESP-1',{model_version:'OLD-MODEL'}),run('CURRENT')]);
  h.backend.items=h.backend.items.map(r=>({...r,state:'READY'}));await h.poll();
  assert.equal(h.view().pendingCapture.captureId,'CURRENT');await h.poll();
  assert.equal(h.calls.filter(c=>c.path.endsWith('/CURRENT')).length,1);
  await act(async()=>h.view().dismissCapture());await h.poll();
  assert.equal(h.view().pendingCapture,null);
  assert.equal(h.backend.items.find(r=>r.capture_id==='CURRENT').state,'PENDING_REVIEW');
  assert.equal(h.backend.items[0].state,'READY');
});

test('explicit review can reopen PENDING_REVIEW and background polls never erase an open label form',async()=>{
  const h=await mount([run('REVIEW','PENDING_REVIEW')]);let reviewed;
  await act(async()=>{reviewed=await h.view().reviewCapture();});assert.equal(reviewed,true);
  assert.equal(h.view().pendingCapture.captureId,'REVIEW');await h.poll();
  assert.equal(h.view().pendingCapture.captureId,'REVIEW');
});

test('disconnect/reconnect does not promote a run that finished while the page was not monitoring',async()=>{
  const h=await mount([run('CURRENT')]);await h.render(telemetry(),false);
  h.backend.items=[run('CURRENT','READY')];const count=h.calls.length;
  await h.render(telemetry(),false);assert.equal(h.calls.length,count);
  await h.render(telemetry(),true);await h.poll();assert.equal(h.view().pendingCapture,null);
  assert.ok(h.calls.every(c=>c.method==='GET'));
});

test('an old device detail response cannot open a modal over a newly selected device',async()=>{
  const h=await mount([run('OLD','READY')]);let release,review;
  h.backend.delayDetail=()=>new Promise(resolve=>{release=resolve;});
  await act(async()=>{review=h.view().reviewCapture();});assert.ok(release);
  h.backend.items=[run('OTHER','OPEN','ESP-2')];await h.render(telemetry('ESP-2'));
  await act(async()=>{release();assert.equal(await review,false);});
  assert.equal(h.view().pendingCapture,null);
});

test('manual review closes the chosen OPEN run only after an explicit user action',async()=>{
  const h=await mount([run('CURRENT')]);assert.ok(h.calls.every(c=>c.method==='GET'));
  await act(async()=>{assert.equal(await h.view().reviewCapture(),true);});
  assert.equal(h.view().pendingCapture.captureId,'CURRENT');
  assert.equal(h.calls.filter(c=>c.method==='POST'&&c.path.endsWith('/CURRENT/close')).length,1);
});

test('historical OPEN runs without the restored calibration policy never auto-prompt',async()=>{
  const h=await mount([run('LEGACY','OPEN','ESP-1',{capture_policy:undefined})]);
  h.backend.items[0].state='READY';await h.poll();
  assert.equal(h.view().pendingCapture,null);
  await act(async()=>{assert.equal(await h.view().reviewCapture(),true);});
  assert.equal(h.view().pendingCapture.captureId,'LEGACY');
});

test('fewer than five post-calibration snapshots remain saved without interrupting the dashboard',async()=>{
  const h=await mount([run('SHORT','OPEN','ESP-1',{sample_count:4})]);
  h.backend.items[0].state='READY';await h.poll();
  assert.equal(h.view().pendingCapture,null);
  assert.equal(h.backend.items[0].state,'READY');
});

test('manual review with no eligible run reports feedback instead of opening a wearer setup dialog',async()=>{
  const h=await mount([]);
  await act(async()=>{assert.equal(await h.view().reviewCapture(),false);});
  assert.equal(h.view().pendingCapture,null);
  assert.match(h.view().captureError,/Chưa có lượt đo sau hiệu chuẩn/);
});
