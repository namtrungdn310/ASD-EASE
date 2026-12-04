import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { createServer } from 'vite';

let server, ReportPeriodPicker, reportCalendarDays;
before(async () => {
  server=await createServer({root:fileURLToPath(new URL('../',import.meta.url)),
    server:{middlewareMode:true,hmr:false,ws:false},appType:'custom',logLevel:'silent'});
  ({ReportPeriodPicker,reportCalendarDays}=await server.ssrLoadModule('/src/components/ReportPeriodPicker.tsx'));
});
after(async()=>{await server?.close();});

test('Vietnamese calendar starts on Monday and handles leap February',()=>{
  const cells=reportCalendarDays(2024,2);
  assert.equal(cells.length,42);
  assert.equal(cells[3],'2024-02-01');
  assert.equal(cells.filter(Boolean).length,29);
  assert.equal(reportCalendarDays(2026,2).filter(Boolean).length,28);
});

test('Vietnamese picker selects dates and months without navigation arrows or browser-native calendars',async()=>{
  const {JSDOM}=await import('jsdom');
  const dom=new JSDOM('<div id="root"></div>',{url:'http://localhost:5173/#reports'});
  const saved=new Map();
  for(const[key,value]of Object.entries({window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,
    IS_REACT_ACT_ENVIRONMENT:true})){
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
    Object.defineProperty(globalThis,key,{value,configurable:true,writable:true});
  }
  const {createRoot}=await import('react-dom/client');
  const root=createRoot(document.getElementById('root'));
  let selected=null;
  const render=period=>React.createElement(ReportPeriodPicker,{period,disabled:false,onChange:value=>{selected=value;}});
  try{
    const year=Number(new Intl.DateTimeFormat('en',{year:'numeric',timeZone:'Asia/Ho_Chi_Minh'}).format(new Date()));
    const marchFirst=`${year}-03-01`;
    const lastFebruary=new Date(`${marchFirst}T00:00:00Z`);lastFebruary.setUTCDate(0);
    const lastFebruaryValue=lastFebruary.toISOString().slice(0,10);
    await React.act(async()=>root.render(render({kind:'day',value:marchFirst})));
    const trigger=document.querySelector('.report-period-picker');
    assert.equal(trigger.textContent,`01/03/${year}`);
    await React.act(async()=>trigger.click());
    let dialog=document.querySelector('[role="dialog"]');
    assert.equal(dialog.lang,'vi');
    assert.deepEqual([...dialog.querySelector('select[aria-label="Năm"]').options].map(option=>Number(option.value)),[year-1,year,year+1]);
    assert.ok(dialog.textContent.includes('Tháng')&&dialog.textContent.includes('Năm')&&dialog.textContent.includes('Hôm nay'));
    assert.deepEqual([...dialog.querySelectorAll('th')].map(cell=>cell.textContent),['T2','T3','T4','T5','T6','T7','CN']);
    assert.equal(dialog.querySelector('input[type="date"],input[type="month"]'),null);
    assert.equal(dialog.querySelector('[aria-label="Tháng trước"],[aria-label="Tháng sau"]'),null);
    await React.act(async()=>{
      const first=dialog.querySelector(`[data-day="${marchFirst}"]`);first.focus();
      first.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));
    });
    assert.equal(document.activeElement.dataset.day,lastFebruaryValue);
    await React.act(async()=>document.activeElement.click());
    assert.equal(selected,lastFebruaryValue);
    assert.equal(document.querySelector('[role="dialog"]'),null);
    assert.equal(document.activeElement === trigger,true);
    await React.act(async()=>root.render(render({kind:'month',value:`${year}-12`})));
    await React.act(async()=>trigger.click());
    dialog=document.querySelector('[role="dialog"]');
    assert.equal(dialog.querySelectorAll('.report-calendar-months button').length,12);
    assert.ok(dialog.textContent.includes('Tháng này'));
    await React.act(async()=>[...dialog.querySelectorAll('button')].find(button=>button.textContent==='Tháng 2').click());
    assert.equal(selected,`${year}-02`);
    await React.act(async()=>trigger.click());
    dialog=document.querySelector('[role="dialog"]');
    await React.act(async()=>dialog.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
    assert.equal(document.querySelector('[role="dialog"]'),null);
    await React.act(async()=>trigger.click());
    await React.act(async()=>document.body.dispatchEvent(new dom.window.Event('pointerdown',{bubbles:true})));
    assert.equal(document.querySelector('[role="dialog"]'),null);
  }finally{
    await React.act(async()=>root.unmount());dom.window.close();
    for(const[key,descriptor]of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}
  }
});
