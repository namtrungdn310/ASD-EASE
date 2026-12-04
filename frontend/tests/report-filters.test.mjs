import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { createServer } from 'vite';

let server, AiReports, listAiReportPage, clearAiReports, todayReportDate, shiftReportPeriod, validReportPeriod;
before(async () => {
  server = await createServer({ root: fileURLToPath(new URL('../', import.meta.url)),
    server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'silent' });
  ({ AiReports } = await server.ssrLoadModule('/src/pages/AiReports.tsx'));
  ({ listAiReportPage, clearAiReports } = await server.ssrLoadModule('/src/api/reports.ts'));
  ({ todayReportDate, shiftReportPeriod, validReportPeriod } = await server.ssrLoadModule('/src/utils/reportPeriod.ts'));
});
after(async () => { await server?.close(); });

test('calendar navigation follows Vietnamese days, leap days and year boundaries', () => {
  assert.equal(todayReportDate(new Date('2026-11-30T17:00:00Z')), '2026-12-01');
  assert.equal(shiftReportPeriod({kind:'day',value:'2024-03-01'},-1),'2024-02-29');
  assert.equal(shiftReportPeriod({kind:'month',value:'2026-12'},1),'2027-01');
  assert.equal(shiftReportPeriod({kind:'month',value:'2026-01'},-1),'2025-12');
  assert.equal(validReportPeriod({kind:'day',value:'2026-02-29'}),false);
});

test('report API rejects an ignored period and never sends an unscoped delete', async () => {
  const saved = globalThis.fetch;
  let calls=0;
  try {
    globalThis.fetch = async (url, options) => {
      calls++;
      assert.equal(url.searchParams.get('period_kind'),'month');
      assert.equal(url.searchParams.get('period'),'2026-12');
      if (options.method==='DELETE') {
        assert.equal(url.searchParams.get('through_event_id'),'77');
        assert.equal(url.searchParams.get('expected_count'),'12');
        return {ok:true,json:async()=>({ok:true,deleted_reports:12})};
      }
      return {ok:true,json:async()=>({items:[],total:0,page:1,page_size:10})};
    };
    await assert.rejects(listAiReportPage('ESP-001',1,new AbortController().signal,{kind:'month',value:'2026-12'}),/backend/);
    assert.equal(await clearAiReports('ESP-001',{kind:'month',value:'2026-12'},77,12,'a'.repeat(32)),12);
    const before=calls;
    await assert.rejects(clearAiReports('ESP-001',{kind:'month',value:'bad'},77,12,'a'.repeat(32)));
    assert.equal(calls,before);
    globalThis.fetch=async()=>({ok:false,status:409});
    await assert.rejects(clearAiReports('ESP-001',{kind:'day',value:'2026-12-03'},77,12,'a'.repeat(32)),/Danh sách đã thay đổi/);
  } finally { globalThis.fetch=saved; }
});

const row = id => ({ id,last_event_id:id,device_id:'ESP-001',session_id:'SESSION',state:'ATTENTION',tier:'MODERATE',
  probability:.85,timestamp_ms:id*1000,end_timestamp_ms:id*1000,duration_ms:0,record_count:1,reason:null,
  created_at:'2026-12-03T03:00:00Z',ended_at:'2026-12-03T03:00:00Z',time_basis:'backend_received_at',
  boot_id:null,data_origin:'UNKNOWN',firmware_version:null,model_version:null,schema_version:null,
  inference_count:null,history_available:false });

test('paired mobile can confirm clear-all for the displayed device and refresh the empty list', async () => {
  const { JSDOM } = await import('jsdom');
  const dom = new JSDOM('<div id="root"></div>', {url:'https://phone.local/#teacher/reports'});
  const saved = new Map();
  let deleted = false, deleteUrl;
  for (const [key,value] of Object.entries({window:dom.window,document:dom.window.document,
    HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true,fetch:async (url, options = {}) => {
      const target = new URL(url);
      if (options.method === 'DELETE') {
        deleteUrl = target; deleted = true;
        assert.equal(options.credentials, 'include');
        return {ok:true,json:async()=>({ok:true,deleted_reports:1})};
      }
      return {ok:true,json:async()=>({items:deleted?[]:[row(7)],total:deleted?0:1,page:1,page_size:Number(target.searchParams.get("page_size")),
        through_event_id:7,scope_revision:'a'.repeat(32)})};
    }})) {
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true,writable:true});
  }
  const {createRoot} = await import('react-dom/client');
  const root = createRoot(document.getElementById('root'));
  try {
    await React.act(async()=>root.render(React.createElement(AiReports,{deviceId:'ESP-001',mobile:true})));
    const remove = document.querySelector('.report-delete-button');
    assert.equal(remove.textContent,'Xóa tất cả'); assert.equal(remove.disabled,false);
    await React.act(async()=>remove.click());
    assert.equal(deleted,false,'opening confirmation does not delete reports');
    const dialog=document.querySelector('[role="dialog"]');
    assert.equal(dialog.querySelector('h3').textContent,'Xóa tất cả báo cáo?');
    assert.ok(dialog.textContent.includes('1 bản ghi của ESP-001'));
    await React.act(async()=>dialog.querySelector('.report-confirm-delete').click());
    assert.equal(deleteUrl.pathname,'/api/v1/reports/ai/all');
    assert.equal(deleteUrl.searchParams.get('device_id'),'ESP-001');
    assert.equal(deleteUrl.searchParams.get('through_event_id'),'7');
    assert.equal(deleteUrl.searchParams.get('scope_revision'),'a'.repeat(32));
    assert.equal(deleteUrl.searchParams.has('period'),false);
    assert.equal(document.querySelector('.report-delete-button').disabled,true);
    assert.ok(document.querySelector('.report-pagination').textContent.includes('Đã xóa 1 bản ghi.'));
  } finally {
    await React.act(async()=>root.unmount()); dom.window.close();
    for(const [key,value]of saved) if(value)Object.defineProperty(globalThis,key,value);else delete globalThis[key];
  }
});

test('filter, paging and scoped confirmation keep the selected period and freeze the deletion cutoff', async () => {
  const { JSDOM } = await import('jsdom');
  const dom = new JSDOM('<div id="root"></div>', { url:'http://localhost:5173/#reports' });
  const descriptors = new Map();
  for (const [key,value] of Object.entries({window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,
    IS_REACT_ACT_ENVIRONMENT:true})) {
    descriptors.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true,writable:true});
  }
  const { createRoot } = await import('react-dom/client');
  const originalFetch=globalThis.fetch;
  const container=document.getElementById('root');
  const root=createRoot(container);
  let cutoff=80,removed=false,deleteUrl=null,reads=[],poll,deferDay=false,releaseDay,failNext=false;
  const nativeTimeout=dom.window.setTimeout.bind(dom.window);
  dom.window.setTimeout=(callback,delay,...args)=> delay===5000 ? (poll=callback,900) : nativeTimeout(callback,delay,...args);
  const today=todayReportDate();
  const dayLabel = today.split('-').reverse().join('/');
  const monthLabel = value => `Tháng ${Number(value.slice(5))}/${value.slice(0,4)}`;
  const findButton=(parent,name)=>[...parent.querySelectorAll('button')].find(button=>button.textContent===name);
  globalThis.fetch=async (url,options={})=>{
    if(options.method==='DELETE') {
      deleteUrl=new URL(url);removed=true;
      return {ok:true,json:async()=>({ok:true,deleted_reports:13})};
    }
    if(url.pathname==='/api/v1/reports/ai') {
      reads.push(new URL(url));
      const mode=url.searchParams.get('period_kind'),period=url.searchParams.get('period'),page=Number(url.searchParams.get('page'));
      if(failNext){failNext=false;throw new Error('network unavailable');}
      if(mode==='day'&&deferDay) return new Promise(resolve=>{releaseDay=resolve;});
      const total=removed?0:mode==='day'&&period!==today?0:mode==='day'?13:22;
      return {ok:true,json:async()=>({items:Array.from({length:Math.max(0,Math.min(10,total-(page-1)*10))},(_,i)=>row((page-1)*10+i+1)),
        total,page,page_size:10,through_event_id:cutoff,scope_revision:'a'.repeat(32),period_kind:mode,period,timezone:'Asia/Ho_Chi_Minh'})};
    }
    const id=Number(url.pathname.split('/').at(-2));
    return {ok:true,json:async()=>({event_id:id,device_id:'ESP-001',session_id:'SESSION',boot_id:null,data_origin:'UNKNOWN',
      firmware_version:null,model_version:null,window_start_ms:0,window_end_ms:id*1000,window_kind:'observation_context',
      model_window_known:false,status:'unavailable',truncated:false,items:[]})};
  };
  try {
    await React.act(async()=>root.render(React.createElement(AiReports,{deviceId:'ESP-001'})));
    assert.equal(container.querySelector('.report-delete-button').textContent,'Xóa tất cả');
    await React.act(async()=>findButton(container,'Ngày').click());
    assert.equal(container.querySelector('.report-period-picker').textContent,dayLabel);
    assert.equal(container.querySelector('input[type="date"], input[type="month"]'),null);
    assert.equal(container.querySelector('[aria-label="Ngày trước"]'),null);
    assert.equal(container.querySelector('.report-table-card').firstElementChild.className,'report-filter-bar');
    assert.equal(container.querySelector('.report-total-badge'),null);
    assert.ok(container.querySelector('.report-pagination').textContent.includes('1–10 / 13'));
    await React.act(async()=>findButton(container,'Sau').click());
    assert.equal(reads.at(-1).searchParams.get('period'),today);
    assert.equal(reads.at(-1).searchParams.get('page'),'2');
    await React.act(async()=>container.querySelector('.report-delete-button').click());
    const dialog=document.querySelector('[role="dialog"]');
    assert.ok(dialog.textContent.includes('13 bản ghi của ESP-001'));
    assert.equal(document.activeElement.textContent,'Hủy');
    cutoff=99;
    await React.act(async()=>poll());
    await React.act(async()=>findButton(dialog,'Xóa 13 bản ghi').click());
    assert.equal(deleteUrl.searchParams.get('through_event_id'),'80');
    assert.equal(deleteUrl.searchParams.get('expected_count'),'13');
    assert.equal(deleteUrl.searchParams.get('period'),today);
    assert.equal(document.querySelector('[role="dialog"]'),null);
    assert.equal(container.querySelector('.report-period-picker').textContent,dayLabel);
    assert.ok(container.textContent.includes('Ngày này chưa có cảnh báo'));
    assert.equal(container.querySelector('.report-delete-button').disabled,true);
    assert.equal(reads.at(-1).searchParams.get('page'),'1');
    await React.act(async()=>findButton(container,'Tháng').click());
    assert.equal(container.querySelector('.report-period-picker').textContent,monthLabel(today.slice(0,7)));
    await React.act(async()=>container.querySelector('.report-period-picker').click());
    const picker=document.querySelector('.report-calendar-popover');
    const previousMonth=shiftReportPeriod({kind:'month',value:today.slice(0,7)},-1);
    await React.act(async()=>{
      const year=picker.querySelector('select[aria-label="Năm"]');
      year.value=previousMonth.slice(0,4);year.dispatchEvent(new dom.window.Event('change',{bubbles:true}));
    });
    await React.act(async()=>findButton(picker,`Tháng ${Number(previousMonth.slice(5))}`).click());
    assert.equal(reads.at(-1).searchParams.get('period'),previousMonth);
    removed=false;deferDay=true;
    await React.act(async()=>findButton(container,'Ngày').click());
    assert.equal(container.querySelector('.report-delete-button').disabled,true);
    await React.act(async()=>findButton(container,'Tháng').click());
    await React.act(async()=>releaseDay({ok:true,json:async()=>({items:[row(99)],total:999,page:1,page_size:10,
      through_event_id:99,scope_revision:'a'.repeat(32),period_kind:'day',period:today,timezone:'Asia/Ho_Chi_Minh'})}));
    assert.equal(findButton(container,'Tháng').getAttribute('aria-pressed'),'true');
    assert.ok(container.querySelector('.report-pagination').textContent.includes('1–10 / 22'));
    failNext=true;
    await React.act(async()=>poll());
    assert.equal(container.querySelectorAll('tbody tr').length,10,'a failed background refresh keeps the loaded table');
    assert.ok(container.querySelector('[role="alert"]'));
  } finally {
    await React.act(async()=>root.unmount());
    dom.window.close();globalThis.fetch=originalFetch;
    for(const [key,descriptor]of descriptors) {
      if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];
    }
  }
});

test('mobile paginates two rows, scrolls after one tap including the selected row, and deletes each period', async () => {
  const {JSDOM} = await import('jsdom');
  const dom = new JSDOM('<main class="teacher-app"><div id="root"></div></main>', {url:'https://phone.local/#teacher/reports'});
  const saved = new Map(), reads = [], scrolls = [], deletions = [];
  let removed = false, releaseHistory;
  const scroller = dom.window.document.querySelector('.teacher-app');
  scroller.scrollTo = options => scrolls.push(options);
  scroller.getBoundingClientRect = () => ({top: 20});
  const findButton = name => [...dom.window.document.querySelectorAll('button')].find(b => b.textContent === name);
  for (const [key,value] of Object.entries({window:dom.window,document:dom.window.document,
    HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true,fetch:async(url, options={}) => {
      const target = new URL(url);
      if (options.method === 'DELETE') {
        deletions.push(target); removed = true;
        return {ok:true,json:async()=>({ok:true,deleted_reports:3})};
      }
      if (target.pathname.endsWith('/history')) {
        const id = Number(target.pathname.split('/').at(-2));
        const result = {ok:true,json:async()=>({event_id:id,device_id:'ESP-001',session_id:'SESSION',boot_id:null,
          data_origin:'UNKNOWN',firmware_version:null,model_version:null,window_start_ms:0,window_end_ms:id*1000,
          window_kind:'observation_context',model_window_known:false,status:'unavailable',truncated:false,items:[]})};
        if (id === 2) return new Promise(resolve => {releaseHistory=()=>resolve(result);});
        return result;
      }
      reads.push(target);
      const page=Number(target.searchParams.get('page')), start=(page-1)*2;
      return {ok:true,json:async()=>({items:removed?[]:[1,2,3].slice(start,start+2).map(row),total:removed?0:3,page,
        page_size:2,through_event_id:3,scope_revision:'a'.repeat(32),period_kind:target.searchParams.get('period_kind'),
        period:target.searchParams.get('period'),timezone:'Asia/Ho_Chi_Minh'})};
    }})) {
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true,writable:true});
  }
  const {createRoot} = await import('react-dom/client');
  const root=createRoot(dom.window.document.getElementById('root'));
  try {
    await React.act(async()=>root.render(React.createElement(AiReports,{deviceId:'ESP-001',mobile:true})));
    assert.equal(reads.at(-1).searchParams.get('page_size'),'2');
    assert.equal(document.querySelectorAll('.report-row').length,2);
    assert.equal(scrolls.length,0,'polling and initial auto-selection do not jump the page');
    document.getElementById('report-detail-panel').getBoundingClientRect=()=>({top:650});
    await React.act(async()=>document.querySelector('.report-row.is-selected .report-select-button').click());
    assert.equal(scrolls.length,1,'a single tap on the already-selected record scrolls too');
    assert.equal(scrolls[0].top,616);
    await React.act(async()=>document.querySelectorAll('.report-row')[1].click());
    assert.equal(scrolls.length,1,'wait for detail to load so the target has its final size');
    await React.act(async()=>releaseHistory());
    assert.equal(scrolls.length,2,'the first tap on another row completes the scroll after loading');
    await React.act(async()=>findButton('Sau').click());
    assert.equal(reads.at(-1).searchParams.get('page'),'2');
    assert.equal(document.querySelectorAll('.report-row').length,1);
    assert.ok(document.querySelector('.report-pagination').textContent.includes('3–3 / 3'));
    for (const [mode,label,kind] of [['Ngày','Xóa ngày này','day'],['Tháng','Xóa tháng này','month']]) {
      removed=false;
      await React.act(async()=>findButton(mode).click());
      assert.equal(document.querySelectorAll('.report-row').length,2);
      assert.equal(findButton(label).disabled,false);
      await React.act(async()=>findButton(label).click());
      const dialog=document.querySelector('[role="dialog"]');
      assert.ok(dialog.textContent.includes('3 bản ghi của ESP-001'));
      await React.act(async()=>dialog.querySelector('.report-confirm-delete').click());
      assert.equal(deletions.at(-1).pathname,'/api/v1/reports/ai');
      assert.equal(deletions.at(-1).searchParams.get('period_kind'),kind);
      assert.equal(deletions.at(-1).searchParams.get('device_id'),'ESP-001');
    }
  } finally {
    await React.act(async()=>root.unmount()); dom.window.close();
    for(const [key,value] of saved) if(value)Object.defineProperty(globalThis,key,value);else delete globalThis[key];
  }
});
