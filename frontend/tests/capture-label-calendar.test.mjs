import assert from 'node:assert/strict';
import { before, after, afterEach, test } from 'node:test';
import React, { act } from 'react';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

let server, DataLabelModal, captureSlots, captureLabelIntervals, saveDatasetCapture, current;
const samples = (seconds, first = 60123) => Array.from({ length: seconds + 1 }, (_, i) => ({
  timestamp_ms: first + i * 1000, hr_bpm: 75, gsr_raw: 1800, gsr_delta: null,
  ax: 0, ay: 0, az: 9.8, gx: 0, gy: 0, gz: 0,
}));
before(async () => {
  server = await createServer({ configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'silent' });
  ({ DataLabelModal } = await server.ssrLoadModule('/src/components/DataLabelModal.tsx'));
  ({ captureSlots, captureLabelIntervals } = await server.ssrLoadModule('/src/utils/captureIntervals.ts'));
  ({ saveDatasetCapture } = await server.ssrLoadModule('/src/api/datasetCapture.ts'));
});
afterEach(async () => { await current?.dispose(); current = null; });
after(async () => { await server?.close(); });

test('36-second capture has four ten-second rows and an exact six-second tail', () => {
  const slots = captureSlots(samples(36));
  assert.deepEqual(slots.map(s => [s.startSeconds, s.endSeconds]), [[0,10],[10,20],[20,30],[30,36]]);
  const parts = captureLabelIntervals(slots, [0,0,1,1], {0:'rest',1:'stress_mild'});
  assert.deepEqual(parts, [
    {start_ms:60123,end_ms:80123,label:0,context:'rest'},
    {start_ms:80123,end_ms:96124,label:1,context:'stress_mild'},
  ]);
  assert.equal(parts.at(-1).end_ms, samples(36).at(-1).timestamp_ms + 1);
});

test('adjacent equal rows merge into a full training interval, blanks stay unannotated', () => {
  const slots = captureSlots(samples(60));
  const merged = captureLabelIntervals(slots, Array(6).fill(0), {0:'active',1:''});
  assert.deepEqual(merged,[{start_ms:60123,end_ms:120124,label:0,context:'active'}]);
  const gaps = captureLabelIntervals(slots,[0,null,0,null,null,null],{0:'rest',1:''});
  assert.equal(gaps.length,2);
  assert.equal(gaps[0].end_ms,70123);
  assert.equal(gaps[1].start_ms,80123);
  assert.equal(captureSlots(samples(30)).length,3,'exact boundary has no extra zero-length row');
  assert.deepEqual(captureSlots([]),[]);
  assert.throws(() => captureLabelIntervals(slots,[1],{0:'',1:''}), /ngữ cảnh cho Stress/);
});

async function mount({onSave,seconds=36,catalog:providedCatalog,onCreateSchool,subjectId='PERSON-1'}={}) {
  const dom = new JSDOM('<div id="root"></div>',{url:'http://localhost:5173'});
  const globals={window:dom.window,document:dom.window.document,navigator:dom.window.navigator,
    HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true};
  const saved=new Map();
  for(const [key,value] of Object.entries(globals)) {
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,writable:true,configurable:true});
  }
  // Initialize the browser renderer only after its DOM exists, so native input
  // events use the browser change-event path rather than the legacy fallback.
  const {createRoot}=await import('react-dom/client');
  const root=createRoot(dom.window.document.getElementById('root'));
  const summary={completed_batches:0,next_batch_number:99,total_samples_before:0,last_subject_id:null,known_subject_ids:[],previous_batch:null};
  const load=async()=>summary;
  const subjectCatalog=providedCatalog??{groups:[{group_id:'individual',name:'Cá nhân',kind:'individual',prefix:'PERSON-',padding:1,subject_ids:['PERSON-1'],next_subject_id:'PERSON-2'}]};
  current={dom,document:dom.window.document,
    cell:(row,label)=>dom.window.document.querySelector(`[data-capture-slot="${row}"][data-capture-label="${label}"]`),
    async click(element) { await act(async()=>element.click()); },
    async pointer(target,type,extra={}) {
      await act(async()=>{
        const event=new dom.window.MouseEvent(type,{bubbles:true,button:0,buttons:type==='pointerup'?0:1,...extra});
        Object.defineProperties(event,{pointerId:{value:1},isPrimary:{value:true}});
        target.dispatchEvent(event);
      });
    },
    async context(label,value) {
      const select=dom.window.document.querySelector(`[aria-label="Ngữ cảnh ${label===0?'No stress':'Stress'}"]`);
      await act(async()=>{select.value=value;select.dispatchEvent(new dom.window.Event('change',{bubbles:true}));});
    },
    async select(id,value){
      const element=dom.window.document.getElementById(id);
      await act(async()=>{element.value=value;element.dispatchEvent(new dom.window.Event('change',{bubbles:true}));});
    },
    async input(id,value){
      const element=dom.window.document.getElementById(id);
      await act(async()=>{
        Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype,'value').set.call(element,value);
        element.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
      });
    },
    async dispose() {
      try { await act(async()=>root.unmount()); }
      finally { dom.window.close(); for(const [key,descriptor] of saved) {
        if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];
      } }
    }};
  await act(async()=>root.render(React.createElement(DataLabelModal,{
    capture:{captureId:'CALENDAR-1',displayBatchNumber:1,deviceId:'ESP-1',sessionId:'S-1',
      capturePolicy:'post-initial-calibration-v1',wearerSubjectId:subjectId,durationSeconds:seconds,samples:samples(seconds)},
    onClose:()=>{},onLoadSummary:load,initialSummary:summary,onSave,
    initialSubjects:subjectCatalog,onLoadSubjects:async()=>subjectCatalog,onCreateSchool,
  })));
  return current;
}

test('drag paints a range, reversing shrinks it, opposite column replaces instead of double-labeling',async()=>{
  const h=await mount();
  assert.equal(h.document.querySelectorAll('tbody tr').length,4);
  assert.equal(h.document.querySelector('input[type="number"]'),null);
  await h.pointer(h.cell(0,0),'pointerdown');
  await h.pointer(h.cell(3,0),'pointerover');
  assert.equal(h.document.querySelectorAll('[aria-pressed="true"]').length,4);
  await h.pointer(h.cell(1,0),'pointerover');
  assert.equal(h.document.querySelectorAll('[aria-pressed="true"]').length,2);
  await h.pointer(h.dom.window,'pointerup');
  await h.pointer(h.cell(0,1),'pointerdown');await h.pointer(h.dom.window,'pointerup');
  assert.equal(h.cell(0,0).getAttribute('aria-pressed'),'false');
  assert.equal(h.cell(0,1).getAttribute('aria-pressed'),'true');
  await h.pointer(h.cell(3,1),'pointerover');
  assert.equal(h.cell(3,1).getAttribute('aria-pressed'),'false','hover without pressing never paints');
});

test('tap/keyboard activation toggles cells; touch hit-testing paints intervening rows and cancel stops painting',async()=>{
  const h=await mount();
  await h.click(h.cell(0,0));assert.equal(h.cell(0,0).getAttribute('aria-pressed'),'true');
  await h.click(h.cell(0,0));assert.equal(h.cell(0,0).getAttribute('aria-pressed'),'false');
  await h.pointer(h.cell(0,1),'pointerdown');
  h.document.elementFromPoint=()=>h.cell(3,1);
  await h.pointer(h.cell(0,1),'pointermove',{clientX:100,clientY:200});
  assert.equal(h.document.querySelectorAll('[aria-pressed="true"]').length,4);
  await h.pointer(h.dom.window,'pointercancel');
  await h.click(h.cell(3,1));
  await h.pointer(h.cell(3,1),'pointerover');
  assert.equal(h.cell(3,1).getAttribute('aria-pressed'),'false');
  await h.click(h.document.querySelector('.capture-calendar-clear'));
  assert.equal(h.document.querySelectorAll('[aria-pressed="true"]').length,0);
});

test('calendar is always visible, bulk choices fill all rows and remain individually editable',async()=>{
  const h=await mount();
  assert.equal(h.document.querySelector('input[type="checkbox"]'),null);
  assert.ok(!h.document.body.textContent.includes('Dữ liệu sau hiệu chuẩn 60 giây đầu.'));
  assert.ok(!h.document.body.textContent.includes('Bấm và kéo xuống để tô.'));
  const buttons=[...h.document.querySelectorAll('.capture-calendar-bulk button')];
  assert.equal(h.document.querySelector('.capture-history-details').open,false);
  assert.equal(h.document.querySelector('.capture-modal-body').contains(h.document.querySelector('.capture-modal-actions')),false);
  assert.ok(h.document.querySelector('[aria-label="No stress hết"]').closest('th').textContent.includes('No stress'));
  assert.ok(!h.document.body.textContent.includes('Đoạn chưa chọn không được đưa vào tập huấn luyện.'));
  await h.click(buttons.find(b=>b.getAttribute('aria-label')==='No stress hết'));
  assert.equal(h.document.querySelectorAll('[data-label="0"][aria-pressed="true"]').length,4);
  assert.equal(h.document.querySelector('.capture-calendar-tools [role="status"]').textContent,'4/4 đoạn đã chọn');
  await h.click(buttons.find(b=>b.getAttribute('aria-label')==='Stress hết'));
  assert.equal(h.document.querySelectorAll('[data-label="1"][aria-pressed="true"]').length,4);
  await h.click(h.cell(3,0));
  assert.equal(h.cell(3,0).getAttribute('aria-pressed'),'true');
  assert.equal(h.cell(3,1).getAttribute('aria-pressed'),'false');
});

test('save requires observed labels and contexts, posts merged real bounds, and locks edits while saving',async()=>{
  let payload,release;
  const h=await mount({onSave:body=>{payload=body;return new Promise(resolve=>{release=resolve;});}});
  const save=h.document.querySelector('.capture-btn-primary');
  await h.click(save);assert.match(h.document.querySelector('[role="alert"]').textContent,/Tô ít nhất/);
  await h.click(h.cell(0,0));await h.click(save);
  assert.match(h.document.querySelector('[role="alert"]').textContent,/ngữ cảnh cho No stress/);
  await h.context(0,'rest');await h.context(1,'stress_high');
  await h.click(h.cell(1,0));await h.click(h.cell(2,1));await h.click(h.cell(3,1));
  await h.click(save);
  assert.equal(payload.capture_id,'CALENDAR-1');
  assert.equal(payload.subject_id,'PERSON-1');
  assert.deepEqual(payload.intervals,[
    {start_ms:60123,end_ms:80123,label:0,context:'rest'},
    {start_ms:80123,end_ms:96124,label:1,context:'stress_high'},
  ]);
  assert.ok([...h.document.querySelectorAll('.capture-calendar-cell')].every(cell=>cell.disabled));
  await act(async()=>{release({saved:true,subject_id:'PERSON-1',window_count:2,sample_count:37});});
});

test('registered people are selectable by school, and the next personal ID is explicit rather than preselected',async()=>{
  let payload;
  const data={groups:[
    {group_id:'individual',name:'Cá nhân',kind:'individual',prefix:'REAL_P',padding:2,subject_ids:['REAL_P01','REAL_P02','REAL_P03'],next_subject_id:'REAL_P04'},
    {group_id:'SCHOOL',name:'THCS Hồ Nghinh',kind:'school',prefix:'THCS_HO_NGHINH_',padding:3,subject_ids:['THCS_HO_NGHINH_001'],next_subject_id:'THCS_HO_NGHINH_002'},
  ]};
  const h=await mount({catalog:data,subjectId:'',onSave:async body=>{payload=body;return {subject_id:body.subject_id,window_count:0,sample_count:37};}});
  const person=h.document.getElementById('capture-subject-select');
  assert.equal(person.value,'');
  assert.ok([...person.options].some(o=>o.value==='REAL_P04'&&o.textContent.includes('Người 4 (mới)')));
  await h.select('capture-subject-group','SCHOOL');
  assert.equal(person.value,'');
  assert.ok([...person.options].some(o=>o.value==='THCS_HO_NGHINH_001'));
  assert.ok(![...person.options].some(o=>o.value==='REAL_P01'));
  await h.select('capture-subject-group','individual');
  await h.select('capture-subject-select','REAL_P04');
  await h.context(0,'rest');
  await h.click(h.document.querySelector('[aria-label="No stress hết"]'));
  await h.click(h.document.querySelector('.capture-btn-primary'));
  assert.equal(payload.subject_id,'REAL_P04');
  assert.equal(payload.create_subject,true);
  assert.equal(payload.subject_group_id,'individual');
});

test('adding a school displays the returned next ID without inventing or auto-selecting a wearer',async()=>{
  const calls=[];
  const h=await mount({subjectId:'',onCreateSchool:async name=>{
    calls.push(name);return {group_id:'THCS_NEW',name,kind:'school',prefix:'THCS_NEW_',padding:3,subject_ids:[],next_subject_id:'THCS_NEW_001'};
  }});
  await h.select('capture-subject-group','__new_school__');
  await h.input('capture-school-name','THCS Mới');
  await h.click(h.document.querySelector('.capture-school-create button'));
  assert.deepEqual(calls,['THCS Mới']);
  assert.equal(h.document.getElementById('capture-subject-group').value,'THCS_NEW');
  const person=h.document.getElementById('capture-subject-select');
  assert.equal(person.value,'');
  assert.equal(person.options[1].value,'THCS_NEW_001');
  assert.ok(person.options[1].textContent.includes('Người 1 (mới)'));
});

test('save API preserves registration intent and surfaces a stale next ID for refreshing the picker',async()=>{
  const saved=globalThis.fetch;
  const body={capture_id:'CALENDAR-1',device_id:'ESP-1',session_id:null,subject_id:'REAL_P04',
    subject_group_id:'individual',create_subject:true,label:0,context:'rest',samples:[],
    intervals:[{start_ms:60000,end_ms:70000,label:0,context:'rest'}]};
  try {
    globalThis.fetch=async(url,options)=>{
      assert.ok(url.endsWith('/dataset/captures/CALENDAR-1/label'));
      const sent=JSON.parse(options.body);
      assert.equal(sent.create_subject,true);assert.equal(sent.subject_group_id,'individual');
      assert.deepEqual(sent.intervals,body.intervals);
      return {ok:true,json:async()=>({saved:true})};
    };
    assert.equal((await saveDatasetCapture(body)).saved,true);
    globalThis.fetch=async()=>({ok:false,status:409,json:async()=>({detail:'SUBJECT_CODE_CHANGED_REFRESH'})});
    await assert.rejects(saveDatasetCapture(body),/SUBJECT_CODE_CHANGED_REFRESH/);
  }finally{globalThis.fetch=saved;}
});
