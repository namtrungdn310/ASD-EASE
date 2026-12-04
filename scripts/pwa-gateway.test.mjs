import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve, join, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import http from 'node:http';
import https from 'node:https';
import { startPwaGateway } from './pwa-gateway.mjs';

test('TLS gateway verifies local CA, proxies teacher cookie securely, and exposes no private files', async () => {
  const root = fileURLToPath(new URL('../', import.meta.url));
  const directory = await mkdtemp(join(tmpdir(),'asd-pwa-test-'));
  let gateway;
  const backend = http.createServer((request,response) => {
    response.writeHead(200, {'Content-Type':'application/json','Set-Cookie':'asd_teacher=test; HttpOnly; Path=/api/v1; SameSite=Lax'});
    response.end(JSON.stringify({origin:request.headers.origin,path:request.url}));
  });
  try {
    const credential=join(directory,'infra/mosquitto/local/dev'); await mkdir(credential,{recursive:true});
    await writeFile(join(credential,'backend.env'),'CORS_ORIGINS=http://localhost:5173\n');
    const python = join(root,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
    const result = spawnSync(python,['-c', 'import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from setup_pwa import setup;setup(Path(sys.argv[2]),"192.168.137.1","demo@example.com")',join(root,'scripts'),directory],{encoding:'utf8'});
    assert.equal(result.status,0,result.stderr);
    const local=join(directory,'infra/pwa/local'),dist=join(directory,'dist');await mkdir(dist);
    await writeFile(join(dist,'index.html'),'<title>ASD-EASE</title>');await writeFile(join(dist,'sw.js'),'/* worker */');
    const old=join(directory,'old');await mkdir(join(old,'assets'),{recursive:true});
    await writeFile(join(old,'assets/old-chunk.js'),'export const old=true;');
    await mkdir(join(dist,'assets'));await writeFile(join(dist,'assets/alarm-test.mp3'),'ID3fixture');
    const setup=JSON.parse(await readFile(join(local,'settings.json'),'utf8'));
    let version={protocol_version:1,build_id:'a'.repeat(64),built_at:new Date().toISOString()};
    await new Promise(done=>backend.listen(0,'127.0.0.1',done));
    gateway=await startPwaGateway({directory:local,dist,bindHost:'127.0.0.1',
      config:{host:'127.0.0.1',hostname:setup.hostname,backendPort:backend.address().port,httpsPort:0,certificatePort:0},
      getRelease:()=>({root:dist,version}),getAssetRoots:async()=>[old]});
    const ca=await readFile(join(local,'tls/ca.pem'));
    function request(path,secure=true,headers={}) {
      return new Promise((yes,no)=>{
        const port=(secure?gateway.gateway:gateway.certificate).address().port;
        const req=(secure?https:http).get({hostname:'127.0.0.1',servername:'localhost',port,path,ca,headers},res=>{let body='';res.setEncoding('utf8');res.on('data',chunk=>body+=chunk);res.on('end',()=>yes({status:res.statusCode,headers:res.headers,body}));});
        req.on('error',no);
      });
    }
    assert.equal((await request('/')).status,200);
    assert.equal((await request('/sw.js')).headers['cache-control'],'no-store');
    assert.equal((await request('/',true,{Host:`${setup.hostname}:${gateway.gateway.address().port}`})).status,200);
    assert.equal((await request('/version.json')).headers['cache-control'],'no-store');
    assert.equal(JSON.parse((await request('/version.json')).body).build_id,'a'.repeat(64));
    version={...version,build_id:'b'.repeat(64)};
    assert.equal(JSON.parse((await request('/version.json')).body).build_id,'b'.repeat(64));
    assert.match((await request('/assets/old-chunk.js')).body,/old=true/);
    assert.equal((await request('/assets/old-chunk.js')).headers['cache-control'],'public, max-age=31536000, immutable');
    const audio=await request('/assets/alarm-test.mp3');
    assert.equal(audio.status,200);assert.equal(audio.headers['content-type'],'audio/mpeg');assert.equal(audio.body,'ID3fixture');
    assert.equal((await request('/',true,{Host:'evil.test'})).status,403);
    for(const path of ['/tls/ca-key.pem','/.env','/__local/session','/%2e%2e/settings.json'])assert.equal((await request(path)).status,404);
    const api=await request('/api/v1/auth/teacher/me',true,{Origin:'https://127.0.0.1:8443'});
    assert.match(api.headers['set-cookie'][0],/; Secure/);
    assert.equal(JSON.parse(api.body).origin,'https://127.0.0.1:8443');
    assert.equal((await request('/ca.cer',false)).status,200);
    assert.equal((await request('/ca-key.pem',false)).status,404);
  } finally {
    await gateway?.close(); await gateway?.close();
    await new Promise(done=>backend.close(done));
    const target=resolve(directory);
    assert.ok(target.startsWith(resolve(tmpdir())+sep));
    await rm(target,{recursive:true,force:true});
  }
});
