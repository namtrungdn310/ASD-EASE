/** Build vào bản riêng, chỉ publish bản đầy đủ; không sửa dữ liệu/phiên đo. */
import { createHash, randomUUID } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, watch } from 'node:fs';
import { mkdir, readFile, writeFile, rename, rm, stat, readdir, open } from 'node:fs/promises';
import { join, resolve, relative, sep } from 'node:path';
import { spawn } from 'node:child_process';

const REQUIRED = ['index.html','sw.js','offline.html','manifest.webmanifest','icons/pwa-192.png','icons/pwa-512.png'];
const SOURCE = /^(src\/|public\/|scripts\/|dev\/|index\.html$|package(?:-lock)?\.json$|tsconfig[^/]*\.json$|vite\.config\.ts$)/;
export function isPwaInput(path) { return SOURCE.test(path.replaceAll('\\','/')) && !path.endsWith('.tsbuildinfo'); }
export function fingerprint(frontend, environment = {}) {
  const hash=createHash('sha256').update('pwa-release-v2');
  function visit(directory) {
    for (const item of readdirSync(directory,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name))) {
      if (item.isSymbolicLink() || ['node_modules','dist','.git','.vite'].includes(item.name)) continue;
      const path=join(directory,item.name), name=relative(frontend,path).replaceAll(sep,'/');
      if (item.isDirectory()) { if (['src','public','scripts','dev'].some(prefix=>name===prefix || name.startsWith(prefix+'/'))) visit(path); }
      else if(isPwaInput(name)) hash.update(name).update(readFileSync(path));
    }
  }
  visit(frontend);
  for (const key of ['VITE_API_BASE_URL','VITE_WS_URL','VITE_DEFAULT_DEVICE_ID','ASD_LAN_HOST','BACKEND_HOST_PORT']) hash.update(key).update(environment[key]??'');
  hash.update(readFileSync(new URL('./pwa-build.mjs',import.meta.url)));
  return hash.digest('hex');
}

async function readJson(path) { return JSON.parse(await readFile(path,'utf8')); }
export async function loadRelease(directory) {
  const pointer=await readJson(join(directory,'current.json')).catch(()=>null);
  if(!pointer || !/^[a-f0-9]{64}$/.test(pointer.build_id)) return null;
  const root=join(directory,'releases',pointer.build_id);
  const version=await readJson(join(root,'version.json')).catch(()=>null);
  if (!version || version.build_id!==pointer.build_id) return null;
  try { for(const file of REQUIRED) if(!(await stat(join(root,file))).isFile()) return null; }
  catch { return null; }
  return {root,version};
}

export async function publishRelease(directory, staging, version) {
  const base=resolve(directory), source=resolve(staging);
  if(!source.startsWith(base+sep) || !/^[a-f0-9]{64}$/.test(version.build_id)) throw Error('PWA_RELEASE_PATH');
  for(const file of REQUIRED) if(!(await stat(join(source,file))).isFile()) throw Error('PWA_RELEASE_INCOMPLETE');
  const html=await readFile(join(source,'index.html'),'utf8');
  for(const match of html.matchAll(/(?:src|href)=["'](\/assets\/[^"']+)["']/g)){
    const asset=resolve(source,'.'+match[1]);
    if(!asset.startsWith(source+sep) || !(await stat(asset)).isFile())throw Error('PWA_RELEASE_CHUNK_MISSING');
  }
  await writeFile(join(source,'version.json'),JSON.stringify(version));
  const target=join(base,'releases',version.build_id);
  await mkdir(join(base,'releases'),{recursive:true});
  // Cùng source có thể đã build trước; bản hiện tại không bị sửa giữa request.
  if(existsSync(target)) {
    let complete=true;
    try {for(const file of REQUIRED)if(!(await stat(join(target,file))).isFile())complete=false;}
    catch {complete=false;}
    if(complete)await rm(source,{recursive:true,force:true});
    else {await rm(target,{recursive:true,force:true});await rename(source,target);}
  } else await rename(source,target);
  const temporary=join(base,`current-${randomUUID()}.tmp`);
  await writeFile(temporary,JSON.stringify({build_id:version.build_id}));
  await rename(temporary,join(base,'current.json'));
  return {root:target,version};
}

export async function releaseRoots(directory) {
  const base=join(directory,'releases');
  const entries=await readdir(base,{withFileTypes:true}).catch(()=>[]);
  const rows=await Promise.all(entries.filter(row=>row.isDirectory() && /^[a-f0-9]{64}$/.test(row.name)).map(async row=>{
    const root=join(base,row.name);return {root,time:(await stat(root)).mtimeMs};
  }));
  return rows.sort((a,b)=>b.time-a.time).map(row=>row.root);
}

export async function pruneReleases(directory, currentId, now=Date.now()) {
  const roots=await releaseRoots(directory);
  for(const root of roots.slice(3)) {
    if(root===join(directory,'releases',currentId)) continue;
    if(now-(await stat(root)).mtimeMs>24*60*60*1000) await rm(root,{recursive:true,force:true});
  }
  // Không giảm xuống <24 giờ để né disk đầy; dừng build mới, giữ bản đang dùng.
  const kept=await releaseRoots(directory);
  // A long editing session can produce >100 small releases while staying well
  // below the disk budget. Keep retention intact; bound count and bytes separately.
  if(kept.length>=512) throw Error('PWA_RELEASE_LIMIT: nhiều bản trong 24 giờ; giữ bản đang dùng, dọn sau thời gian lưu.');
  let bytes=0;
  async function measure(path) {
    for(const entry of await readdir(path,{withFileTypes:true})){
      if(entry.isSymbolicLink())throw Error('PWA_RELEASE_SYMLINK');
      const file=join(path,entry.name);
      if(entry.isDirectory())await measure(file);else bytes+=(await stat(file)).size;
    }
  }
  for(const path of kept)await measure(path);
  if(bytes>512*1024*1024)throw Error('PWA_RELEASE_LIMIT: bản lưu vượt 512 MiB; giữ bản đang dùng.');
}

async function buildLock(directory) {
  const path=join(directory,'.build.lock'),token=randomUUID();
  let handle;
  for(let attempt=0;attempt<2;attempt++){
    try{handle=await open(path,'wx');break;}
    catch(error){
      if(error.code!=='EEXIST')throw error;
      const owner=await readJson(path).catch(()=>null);
      let dead=false;
      if(Number.isInteger(owner?.pid) && owner.pid>0){
        try{process.kill(owner.pid,0);}catch(error){dead=error.code==='ESRCH';}
      }
      if(!dead || attempt===1)throw Error('PWA_BUILD_LOCK: một launcher đang chạy hoặc lock cần kiểm tra; không chạy hai phiên.');
      await rm(path);
    }
  }
  await handle.writeFile(JSON.stringify({pid:process.pid,token}));await handle.close();
  // Chỉ xóa lock thuộc chính builder này, không chạm lock của lần chạy khác.
  return async()=>{if((await readJson(path).catch(()=>null))?.token===token)await rm(path,{force:true});};
}

export async function startPwaBuild({root,directory,environment=process.env,onPublish=()=>{},log=console.log, buildImpl,signal}) {
  const frontend=join(root,'frontend'); await mkdir(directory,{recursive:true});
  const unlock=await buildLock(directory);
  let current=await loadRelease(directory), closed=false, running=null, timer, dirty=false, child=null;
  async function run(executable,args) {
    await new Promise((yes,no)=>{
      child=spawn(executable,args,{cwd:frontend,env:environment,stdio:'inherit'});
      child.once('error',no); child.once('close',code=>{child=null;code===0?yes():no(Error('PWA_BUILD_FAILED'));});
    });
  }
  async function build() {
    const id=fingerprint(frontend,environment);
    if(current?.version.build_id===id) return current;
    await pruneReleases(directory,current?.version.build_id);
    const staging=join(directory,`staging-${randomUUID()}`);
    try {
      if(buildImpl) await buildImpl(staging);
      else {
        log('Đang build giao diện điện thoại…');
        await run(process.execPath,[join(frontend,'node_modules/typescript/bin/tsc'),'-b']);
        await run(process.execPath,[join(frontend,'scripts/build-pwa-icons.mjs')]);
        // staging là thư mục mới riêng trong runtime đã xác định; không xóa dist đang phục vụ.
        await run(process.execPath,[join(frontend,'node_modules/vite/bin/vite.js'),'build','--outDir',staging,'--emptyOutDir']);
      }
      // Có sửa file trong lúc build: bỏ bản trộn, lượt tiếp theo lấy snapshot mới.
      if(fingerprint(frontend,environment)!==id) { dirty=true; return current; }
      const worker=await readFile(join(staging,'sw.js'),'utf8');
      await writeFile(join(staging,'sw.js'),worker.replace("'asd-ease-static-v1'",`'asd-ease-static-${id}'`)+`\n/* build ${id} */\n`);
      const html=await readFile(join(staging,'index.html'),'utf8');
      await writeFile(join(staging,'index.html'),html.replace('<head>',`<head><meta name="asd-build-id" content="${id}">`));
      current=await publishRelease(directory,staging,{protocol_version:1,build_id:id,built_at:new Date().toISOString()});
      onPublish(current); log('Giao diện điện thoại đã sẵn sàng.'); return current;
    } finally {
      if(existsSync(staging)) await rm(staging,{recursive:true,force:true});
    }
  }
  const drain=async()=>{
    while(dirty && !closed) {dirty=false; try{await build();}catch(error){log('Chưa build được giao diện mới; giữ bản tốt trước đó. '+error.message);}}
  };
  const trigger=()=>{
    if(closed)return;dirty=true;clearTimeout(timer);
    timer=setTimeout(()=>{if(!running)running=drain().finally(()=>{running=null;});},500);
  };
  // Theo dõi trước initial build để không mất thay đổi giữa hai giai đoạn.
  let watcher,closing;
  const close=()=>closing??=(async()=>{
    closed=true;clearTimeout(timer);watcher?.close();child?.kill('SIGTERM');await running;
    signal?.removeEventListener('abort',abort);await unlock();
  })();
  const abort=()=>void close();
  try{
    if(signal?.aborted)throw Error('PWA_BUILD_STOPPED');
    watcher=watch(frontend,{recursive:true},(event,path)=>{if(path && isPwaInput(path))trigger();});
    signal?.addEventListener('abort',abort,{once:true});
    watcher.on('error',()=>log('Chưa theo dõi được file frontend. Chạy lại npm run dev.'));
    dirty=true;running=drain().finally(()=>{running=null;});await running;
    if(!current)throw Error('Chưa có bản PWA hợp lệ; sửa lỗi build rồi chạy lại.');
    return {get current(){return current;},close};
  }catch(error){await close();throw error;}
}
