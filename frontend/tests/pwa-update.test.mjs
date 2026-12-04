import assert from 'node:assert/strict';
import {test,before,after} from 'node:test';
import React,{act} from 'react';
import {JSDOM} from 'jsdom';
import {createServer} from 'vite';
import {fileURLToPath} from 'node:url';
let vite,Component,valid,prepare;
before(async()=>{
  vite=await createServer({configFile:false,root:fileURLToPath(new URL('../',import.meta.url)),
    define:{'import.meta.env.PROD':'true'},server:{middlewareMode:true,hmr:false,ws:false},logLevel:'silent'});
  const module=await vite.ssrLoadModule('/src/components/PwaUpdateNotice.tsx');Component=module.PwaUpdateNotice;valid=module.validPwaVersion;
  ({preparePwaPageUpdate:prepare}=await vite.ssrLoadModule('/src/utils/pwaUpdate.ts'));
});
after(async()=>vite?.close());
async function mount(run,{workerHangs=false,pageBuild='b'.repeat(64),failPage=false}={}){
  const dom=new JSDOM(`<head><meta name="asd-build-id" content="${'a'.repeat(64)}"></head><body><div id="root"></div></body>`,{url:'https://asd-ease-test.local:8443/#teacher',pretendToBeVisual:true});
  const saved=new Map();const set=(key,value)=>{saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});};
  set('window',dom.window);set('document',dom.window.document);set('navigator',dom.window.navigator);set('HTMLElement',dom.window.HTMLElement);set('IS_REACT_ACT_ENVIRONMENT',true);
  Object.defineProperty(dom.window,'isSecureContext',{value:true});
  let updateCalls=0,activate=0;const events=new dom.window.EventTarget();const navigations=[],requests=[];
  const worker={postMessage(message){assert.equal(message.type,'ASD_ACTIVATE_UPDATE');activate++;events.dispatchEvent(new dom.window.Event('controllerchange'));}};
  const registration={waiting:worker,update:()=>{updateCalls++;return workerHangs?new Promise(()=>{}):Promise.resolve();}};
  Object.defineProperty(dom.window.navigator,'serviceWorker',{value:{register:async()=>registration,ready:Promise.resolve(registration),
    addEventListener:events.addEventListener.bind(events),removeEventListener:events.removeEventListener.bind(events)}});
  set('fetch',async(url,options)=>{
    assert.equal(options.cache,'no-store');assert.equal(options.credentials,'omit');requests.push(url);
    if(url==='/index.html')return {ok:!failPage,text:async()=>`<meta name="asd-build-id" content="${pageBuild}">`};
    assert.equal(url,'/version.json');return {ok:true,json:async()=>({protocol_version:1,build_id:'b'.repeat(64)})};
  });
  const {createRoot}=await import('react-dom/client');const root=createRoot(dom.window.document.getElementById('root'));
  try{await run({root,dom,counts:()=>({updateCalls,activate}),requests,navigations,navigate:url=>navigations.push(url)});}
  finally{await act(async()=>root.unmount());dom.window.close();for(const [key,descriptor]of saved)if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}
}
test('metadata validation rejects unsupported or incomplete versions',()=>{
  assert.equal(valid({protocol_version:1,build_id:'a'.repeat(64)}),true);
  for(const value of [null,{}, {protocol_version:2,build_id:'a'.repeat(64)},{protocol_version:1,build_id:'bad'}])assert.equal(valid(value),false);
});
test('the centered update dialog waits only for an in-flight user operation',async()=>mount(async({root,dom,counts})=>{
  await act(async()=>root.render(React.createElement(Component,{blocked:true})));
  assert.equal(dom.window.document.querySelector('[role="dialog"]'),null);
  assert.deepEqual(counts(),{updateCalls:0,activate:0});
  await act(async()=>root.render(React.createElement(Component,{blocked:false})));
  const dialog=dom.window.document.querySelector('[role="dialog"]');
  assert.equal(dialog.getAttribute('aria-modal'),'true');
  assert.equal(dialog.parentElement.className,'pwa-update-backdrop');
  assert.equal(dom.window.document.querySelector('.pwa-update-primary').disabled,false);
  // Không tự cập nhật chỉ vì vừa ACK xong/mở chặn.
  assert.deepEqual(counts(),{updateCalls:0,activate:0});
}));
test('a tap loads the verified new page even if worker update never resolves; rapid taps navigate once',async()=>mount(async({root,dom,navigations,navigate,requests})=>{
  await act(async()=>root.render(React.createElement(Component,{navigate})));
  const button=dom.window.document.querySelector('.pwa-update-primary');
  await act(async()=>{button.click();button.click();});
  assert.equal(navigations.length,1);
  const target=new URL(navigations[0]);
  assert.equal(target.origin,dom.window.location.origin);assert.equal(target.hash,'#teacher');
  assert.equal(target.searchParams.get('pwa_build'),'b'.repeat(64));
  assert.equal(requests.filter(path=>path==='/index.html').length,1);
},{workerHangs:true}));

test('a missing or mismatched HTML release keeps the current page and allows retry',async()=>{
  for(const options of [{failPage:true},{pageBuild:'c'.repeat(64)}])await mount(async({root,dom,navigations,navigate})=>{
    await act(async()=>root.render(React.createElement(Component,{navigate})));
    await act(async()=>dom.window.document.querySelector('.pwa-update-primary').click());
    assert.equal(navigations.length,0);assert.match(dom.window.document.body.textContent,/Chưa cập nhật được/);
    assert.equal(dom.window.document.querySelector('.pwa-update-primary').disabled,false);
  },options);
});

test('an update cannot navigate after unmount while its new page is loading',async()=>mount(async({root,dom,navigations,navigate})=>{
  const previous=globalThis.fetch;let release;
  globalThis.fetch=(url,options)=>url==='/index.html'?new Promise(resolve=>{release=()=>resolve({ok:true,text:async()=>`<meta name="asd-build-id" content="${'b'.repeat(64)}">`});}):previous(url,options);
  await act(async()=>root.render(React.createElement(Component,{navigate})));
  await act(async()=>dom.window.document.querySelector('.pwa-update-primary').click());
  assert.ok(release);await act(async()=>root.unmount());
  await act(async()=>release());assert.equal(navigations.length,0);
}));

test('an in-flight action blocks navigation even after the update button was tapped',async()=>mount(async({root,dom,navigations,navigate})=>{
  const previous=globalThis.fetch;let release;
  globalThis.fetch=(url,options)=>url==='/index.html'?new Promise(resolve=>{release=()=>resolve({ok:true,text:async()=>`<meta name="asd-build-id" content="${'b'.repeat(64)}">`});}):previous(url,options);
  await act(async()=>root.render(React.createElement(Component,{navigate})));
  await act(async()=>dom.window.document.querySelector('.pwa-update-primary').click());
  await act(async()=>root.render(React.createElement(Component,{navigate,blocked:true})));
  await act(async()=>release());assert.equal(navigations.length,0);
}));

test('a newly published release appears while open and on resume, without clearing phone data',async()=>mount(async({root,dom})=>{
  let build='a'.repeat(64);const intervals=[];
  dom.window.setInterval=(fn,ms)=>{intervals.push({fn,ms});return intervals.length;};
  dom.window.clearInterval=()=>{};
  globalThis.fetch=async()=>({ok:true,json:async()=>({protocol_version:1,build_id:build})});
  await act(async()=>root.render(React.createElement(Component)));
  assert.equal(dom.window.document.querySelector('[role="dialog"]'),null);
  build='b'.repeat(64);
  const poll=intervals.find(item=>item.ms===5000);assert.ok(poll);
  await act(async()=>poll.fn());
  assert.ok(dom.window.document.querySelector('[role="dialog"]'));
  build='a'.repeat(64);
  await act(async()=>dom.window.dispatchEvent(new dom.window.Event('pageshow')));
  assert.equal(dom.window.document.querySelector('[role="dialog"]'),null);
  build='c'.repeat(64);
  await act(async()=>dom.window.dispatchEvent(new dom.window.Event('online')));
  assert.ok(dom.window.document.querySelector('[role="dialog"]'));
}));

test('the page check retries an atomic publish race once and preserves teacher route and device',async()=>mount(async({dom})=>{
  dom.window.history.replaceState(null,'','/#teacher?device=ESP32-001');
  let pages=0;const previous=globalThis.fetch;
  globalThis.fetch=async(url,options)=>url==='/index.html'?{ok:true,text:async()=>`<meta name="asd-build-id" content="${(++pages===1?'c':'b').repeat(64)}">`}:previous(url,options);
  const target=await prepare(new AbortController().signal);
  assert.equal(pages,2);assert.equal(target.hash,'#teacher?device=ESP32-001');
  assert.equal(target.origin,dom.window.location.origin);
}));

test('the update card has only one action and does not update automatically',async()=>mount(async({root,dom,counts,navigations})=>{
  await act(async()=>root.render(React.createElement(Component)));
  assert.equal(dom.window.document.querySelectorAll('.pwa-update-actions button').length,1);
  assert.equal(dom.window.document.querySelector('.pwa-update-primary'),dom.window.document.activeElement);
  assert.doesNotMatch(dom.window.document.body.textContent,/Để sau/);
  await act(async()=>dom.window.document.querySelector('.pwa-update-backdrop').click());
  assert.ok(dom.window.document.querySelector('[role="dialog"]'));
  await act(async()=>dom.window.document.dispatchEvent(new dom.window.Event('visibilitychange')));
  assert.ok(dom.window.document.querySelector('[role="dialog"]'));
  assert.deepEqual(counts(),{updateCalls:0,activate:0});assert.equal(navigations.length,0);
  globalThis.fetch=async()=>({ok:true,json:async()=>({protocol_version:1,build_id:'c'.repeat(64)})});
  await act(async()=>dom.window.document.dispatchEvent(new dom.window.Event('visibilitychange')));
  assert.ok(dom.window.document.querySelector('[role="dialog"]'));
}));

test('dialog keeps focus on the update action; Escape does not defer it',async()=>mount(async({root,dom,counts})=>{
  await act(async()=>root.render(React.createElement(Component)));
  const dialog=dom.window.document.querySelector('[role="dialog"]');
  const first=dialog.querySelector('button'),last=dialog.querySelector('.pwa-update-primary');
  last.focus();
  await act(async()=>last.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Tab',bubbles:true,cancelable:true})));
  assert.equal(dom.window.document.activeElement,first);
  await act(async()=>first.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Escape',bubbles:true})));
  assert.ok(dom.window.document.querySelector('[role="dialog"]'));
  assert.deepEqual(counts(),{updateCalls:0,activate:0});
}));
