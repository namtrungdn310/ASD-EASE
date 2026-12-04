import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';
let server, api;
before(async()=>{
  server=await createServer({configFile:false,root:fileURLToPath(new URL('../',import.meta.url)),server:{middlewareMode:true,hmr:false,ws:false},logLevel:'silent'});
  api=await server.ssrLoadModule('/src/api/alerts.ts');
});
after(async()=>server?.close());

test('pairing requires same-origin capability, and concurrent StrictMode requests consume a PIN only once',async()=>{
  const previousWindow=globalThis.window, previousFetch=globalThis.fetch;
  let calls=0, release;
  const location=new URL('https://192.168.137.1:8443/#teacher?pair=PAIR-1&pin=123456');
  globalThis.window={location};
  globalThis.fetch=async(url,options)=>{
    calls++;
    assert.equal(new URL(url).origin,location.origin);
    assert.deepEqual(JSON.parse(options.body),{pair_id:'PAIR-1',pin:'123456'});
    return new Promise(resolve=>release=()=>resolve({ok:true}));
  };
  try {
    assert.deepEqual(api.parseTeacherPairingLink(location.href),{pairId:'PAIR-1',pin:'123456'});
    assert.throws(()=>api.parseTeacherPairingLink('https://evil.test/#teacher?pair=PAIR-1'));
    assert.throws(()=>api.parseTeacherPairingLink(location.origin+'/#teacher?pin=123456'));
    const a=api.pairTeacherPhoneSession('123456'),b=api.pairTeacherPhoneSession('123456');
    assert.equal(calls,1);release();await Promise.all([a,b]);
  } finally { globalThis.window=previousWindow;globalThis.fetch=previousFetch; }
});
