import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve,sep} from 'node:path';
import {startPwaBuild,loadRelease,publishRelease,releaseRoots,pruneReleases,isPwaInput} from './pwa-build.mjs';
const required=['index.html','sw.js','offline.html','manifest.webmanifest','icons/pwa-192.png','icons/pwa-512.png'];
async function fixture(run){
  const root=await mkdtemp(join(tmpdir(),'asd-pwa-build-'));
  try{await mkdir(join(root,'frontend/src'),{recursive:true});await writeFile(join(root,'frontend/src/a.ts'),'first');await run(root);}
  finally{assert.ok(resolve(root).startsWith(resolve(tmpdir())+sep));await rm(root,{recursive:true,force:true});}
}
async function output(path,text='first'){
  await mkdir(join(path,'icons'),{recursive:true});
  for(const file of required)await writeFile(join(path,file),file==='index.html'?'<head></head>':file==='sw.js'?"const CACHE = 'asd-ease-static-v1';":text);
}
test('publisher rejects incomplete staging without changing the current pointer',async()=>fixture(async root=>{
  const directory=join(root,'runtime'),staging=join(directory,'staging');await mkdir(staging,{recursive:true});
  const version={build_id:'a'.repeat(64),protocol_version:1};
  await assert.rejects(publishRelease(directory,staging,version));assert.equal(await loadRelease(directory),null);
  await output(staging);await publishRelease(directory,staging,version);
  assert.equal((await loadRelease(directory)).version.build_id,version.build_id);
}));
test('watcher publishes a new version, preserves the good version on failure and reuses unchanged builds',async()=>fixture(async root=>{
  const directory=join(root,'runtime');let builds=0,fail=false;const messages=[];
  const buildImpl=async path=>{builds++;if(fail)throw Error('type error');await output(path);};
  let builder=await startPwaBuild({root,directory,buildImpl,environment:{},log:m=>messages.push(m)});
  const first=builder.current.version.build_id;await builder.close();
  builder=await startPwaBuild({root,directory,buildImpl,environment:{},log:m=>messages.push(m)});
  assert.equal(builds,1);
  try{
    fail=true;await writeFile(join(root,'frontend/src/a.ts'),'bad');
    await new Promise(resolve=>setTimeout(resolve,800));
    assert.equal(builder.current.version.build_id,first);
    fail=false;await writeFile(join(root,'frontend/src/a.ts'),'second');
    const until=Date.now()+4000;while(builder.current.version.build_id===first && Date.now()<until)await new Promise(resolve=>setTimeout(resolve,80));
    assert.notEqual(builder.current.version.build_id,first);
    assert.equal((await releaseRoots(directory)).length,2);
    assert.match(await readFile(join(builder.current.root,'index.html'),'utf8'),/asd-build-id/);
    assert.ok(messages.some(message=>message.includes('giữ bản tốt')));
  }finally{await builder.close();}
}));
test('input filter excludes output and dependencies and includes public/config changes',()=>{
  for(const name of ['src/a.tsx','public/sw.js','public/icons/pwa-192.png','vite.config.ts'])assert.equal(isPwaInput(name),true);
  for(const name of ['node_modules/a.ts','dist/index.html','tsconfig.tsbuildinfo','tests/a.test.mjs'])assert.equal(isPwaInput(name),false);
});
test('a second builder cannot race the same runtime; close releases the lock',async()=>fixture(async root=>{
  const directory=join(root,'runtime'),options={root,directory,buildImpl:output,environment:{},log:()=>{}};
  const first=await startPwaBuild(options);
  await assert.rejects(startPwaBuild(options),/PWA_BUILD_LOCK/);
  await first.close();await first.close();
  const second=await startPwaBuild(options);await second.close();
}));

test('many small fresh releases do not block updates or lose retained client assets; count stays bounded',async()=>fixture(async root=>{
  const directory=join(root,'runtime');
  const id=value=>value.toString(16).padStart(64,'0');
  await Promise.all(Array.from({length:101},(_,i)=>mkdir(join(directory,'releases',id(i)),{recursive:true})));
  await pruneReleases(directory,id(0));
  assert.equal((await releaseRoots(directory)).length,101,'never discard fresh assets to make room for a build');
  await Promise.all(Array.from({length:411},(_,i)=>mkdir(join(directory,'releases',id(i+101)),{recursive:true})));
  await assert.rejects(pruneReleases(directory,id(0)),/PWA_RELEASE_LIMIT/);
  assert.equal((await releaseRoots(directory)).length,512);
}));
