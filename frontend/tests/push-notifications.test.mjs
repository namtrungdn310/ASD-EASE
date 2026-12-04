import assert from 'node:assert/strict';
import { before, after, afterEach, test } from 'node:test';
import React, { act } from 'react';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';
let server, PushNotifications, cleanup;
before(async()=>{
  server=await createServer({configFile:false,root:fileURLToPath(new URL('../',import.meta.url)),plugins:[react()],
    define:{'import.meta.env.PROD':'true'},server:{middlewareMode:true,hmr:false,ws:false},logLevel:'silent'});
  ({PushNotifications}=await server.ssrLoadModule('/src/components/PushNotifications.tsx'));
});
afterEach(async()=>{await cleanup?.();cleanup=null;});
after(async()=>server?.close());

async function mount({installed=true,permission='granted',compact=false}={}) {
  const dom=new JSDOM('<div id="root"></div>',{url:'https://192.168.137.1:8443/#teacher'});
  const requests=[],events=[],saved=new Map();
  Object.defineProperty(dom.window,'isSecureContext',{value:true});
  dom.window.matchMedia=()=>({matches:installed});
  Object.defineProperty(dom.window.navigator,'userAgent',{value:'iPhone'});
  let subscription=null,subscribed=false;
  const registration={pushManager:{
    getSubscription:async()=>subscription,
    subscribe:async()=>{ events.push('subscribe');subscription={endpoint:'https://web.push.apple.com/TEST',options:{},
      toJSON:()=>({endpoint:'https://web.push.apple.com/TEST',keys:{auth:'a',p256dh:'b'}}),unsubscribe:async()=>{events.push('unsubscribe');subscription=null;return true;}};return subscription;}
  }};
  Object.defineProperty(dom.window.navigator,'serviceWorker',{value:{register:async()=>registration,ready:Promise.resolve(registration)}});
  const Notification={requestPermission:()=>{events.push('permission');return Promise.resolve(permission);}};
  Object.defineProperty(dom.window,'Notification',{value:Notification});
  Object.defineProperty(dom.window,'PushManager',{value:function(){}});
  const globals={window:dom.window,document:dom.window.document,navigator:dom.window.navigator,Notification,
    IS_REACT_ACT_ENVIRONMENT:true,fetch:async(url,options)=>{
      const path=new URL(url).pathname;requests.push({path,options});events.push(path.split('/').at(-1));
      let value={};
      if(path.endsWith('/config'))value={enabled:true,public_key:'BAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'};
      if(path.endsWith('/status'))value={subscribed,device_ids:subscribed?['ESP-001']:[]};
      if(path.endsWith('/subscriptions'))subscribed=options.method!=='DELETE';
      return {ok:true,json:async()=>value};
    }};
  for(const [key,value] of Object.entries(globals)){
    saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));Object.defineProperty(globalThis,key,{value,writable:true,configurable:true});
  }
  const {createRoot}=await import('react-dom/client');const root=createRoot(dom.window.document.getElementById('root'));
  cleanup=async()=>{await act(async()=>root.unmount());dom.window.close();for(const [key,descriptor]of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}};
  await act(async()=>root.render(React.createElement(PushNotifications,{deviceIds:['ESP-001'],compact,
    ...(compact ? {onEnableGesture:()=>events.push('arm-sound'),onEnabledChange:value=>events.push(`enabled:${value}`)} : {})})));
  return {dom,events,requests,get button(){return dom.window.document.querySelector('button');},get text(){return dom.window.document.body.textContent;},click:async()=>act(async()=>dom.window.document.querySelector('button').click())};
}

test('iPhone Safari explains home-screen installation and never prompts before installation',async()=>{
  const h=await mount({installed:false});
  assert.equal(h.button,null);assert.ok(h.text.includes('Màn hình chính'));assert.equal(h.requests.length,0);
});

test('installed PWA requests permission from the tap then registers scoped push, and can unsubscribe',async()=>{
  const h=await mount();assert.ok(!h.button.disabled);
  h.events.length=0;await h.click();
  assert.equal(h.events[0],'permission');assert.equal(h.button.getAttribute('aria-pressed'),'true');
  const registration=h.requests.find(r=>r.path.endsWith('/subscriptions'));
  assert.deepEqual(JSON.parse(registration.options.body).device_ids,['ESP-001']);
  await h.click();assert.equal(h.button.getAttribute('aria-pressed'),'false');
  assert.ok(h.events.includes('unsubscribe'));assert.equal(h.requests.at(-1).options.method,'DELETE');
});

test('denied permission never registers or claims push is enabled',async()=>{
  const h=await mount({permission:'denied'});await h.click();
  assert.equal(h.button.getAttribute('aria-pressed'),'false');
  assert.ok(!h.events.includes('subscribe'));assert.ok(h.text.includes('cài đặt'));
});

test('compact onboarding prepares sound in the tap before iOS permission and reports completed setup',async()=>{
  const h=await mount({compact:true});
  h.events.length=0;
  await h.click();
  assert.equal(h.events[0],'arm-sound');
  assert.equal(h.events[1],'permission');
  assert.ok(h.events.includes('enabled:true'));
  assert.equal(h.button,null); // Sound control takes its place, no settings section.
  assert.equal(h.dom.window.document.querySelector('.push-settings'),null);
});
