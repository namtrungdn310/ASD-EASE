/** HTTPS LAN for the built phone app; never serves source, credentials or keys. */
import https from 'node:https';
import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { resolve, extname, sep } from 'node:path';

const TYPES = { '.html':'text/html; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8',
  '.json':'application/json', '.webmanifest':'application/manifest+json', '.png':'image/png', '.svg':'image/svg+xml', '.ico':'image/x-icon', '.woff2':'font/woff2', '.mp3':'audio/mpeg' };

export async function startPwaGateway({ directory, dist, config, bindHost = config.bindAddress ?? config.host,
  getRelease = () => ({root:resolve(dist),version:null}), getAssetRoots = async () => [] }) {
  const root = resolve(dist);
  const sockets = new Set();
  const allowed = request => {
    const port = request.socket.localPort;
    return [config.hostname, config.bindAddress, config.host, 'localhost', '127.0.0.1'].filter(Boolean)
      .some(host => request.headers.host?.toLowerCase() === `${host}:${port}`);
  };
  const gateway = https.createServer({ key: await readFile(resolve(directory,'tls/server-key.pem')),
    cert: await readFile(resolve(directory,'tls/server.pem')), minVersion: 'TLSv1.2' }, async (request, response) => {
    response.setHeader('X-Content-Type-Options','nosniff');
    response.setHeader('Referrer-Policy','no-referrer');
    response.setHeader('Cache-Control','no-store');
    if (!allowed(request)) { response.writeHead(403).end(); return; }
    let pathname;
    try { pathname = decodeURIComponent(new URL(request.url,'https://localhost').pathname); }
    catch { response.writeHead(400).end(); return; }
    if (pathname.startsWith('/api/v1/')) {
      const upstream = http.request({ hostname:'127.0.0.1', port:config.backendPort, path:request.url, method:request.method,
        headers:{ ...request.headers, host:`127.0.0.1:${config.backendPort}`, 'x-forwarded-proto':'https' } }, result => {
        const headers = { ...result.headers, 'cache-control':'no-store' };
        if (headers['set-cookie']) headers['set-cookie'] = headers['set-cookie'].map(cookie =>
          /^asd_teacher=/.test(cookie) && !/;\s*secure(?:;|$)/i.test(cookie) ? `${cookie}; Secure` : cookie);
        response.writeHead(result.statusCode ?? 502,headers); result.pipe(response);
      });
      upstream.setTimeout(10000,() => upstream.destroy());
      upstream.on('error',() => { if (!response.headersSent) response.writeHead(502); response.end(); });
      request.on('aborted',() => upstream.destroy()); request.pipe(upstream); return;
    }
    if (!['GET','HEAD'].includes(request.method) || pathname.startsWith('/__local/') || pathname.split('/').some(part=>part.startsWith('.'))) {
      response.writeHead(404).end(); return;
    }
    const release=getRelease();
    if(pathname==='/version.json'){
      if(!release?.version){response.writeHead(503).end();return;}
      response.setHeader('Content-Type','application/json; charset=utf-8');
      response.writeHead(200);response.end(request.method==='HEAD'?undefined:JSON.stringify(release.version));return;
    }
    const activeRoot=resolve(release?.root??root);
    let file = resolve(activeRoot, pathname === '/' ? 'index.html' : '.' + pathname);
    if (!file.startsWith(activeRoot + sep)) { response.writeHead(404).end(); return; }
    try {
      if(pathname.startsWith('/assets/') && !await stat(file).catch(()=>null)) {
        for(const previousRoot of await getAssetRoots()) {
          const candidate=resolve(previousRoot,'.'+pathname);
          if(candidate.startsWith(resolve(previousRoot)+sep) && await stat(candidate).catch(()=>null)){file=candidate;break;}
        }
      }
      if (!(await stat(file)).isFile()) throw Error('not a file');
      const body = await readFile(file);
      response.setHeader('Content-Type',TYPES[extname(file)] ?? 'application/octet-stream');
      if (pathname === '/sw.js') response.setHeader('Service-Worker-Allowed','/');
      if (pathname.startsWith('/assets/')) response.setHeader('Cache-Control','public, max-age=31536000, immutable');
      response.writeHead(200); response.end(request.method === 'HEAD' ? undefined : body);
    } catch { response.writeHead(404).end(); }
  });
  gateway.on('upgrade',(request,socket,head) => {
    if (!allowed(request) || !request.url.startsWith('/api/v1/ws/')) { socket.destroy(); return; }
    const upstream = http.request({ hostname:'127.0.0.1', port:config.backendPort, path:request.url,
      headers:{...request.headers,host:`127.0.0.1:${config.backendPort}`,'x-forwarded-proto':'https'} });
    upstream.on('upgrade',(result,peer,peerHead) => {
      sockets.add(peer); peer.on('close', () => sockets.delete(peer));
      socket.write(`HTTP/1.1 101 Switching Protocols\r\n${Object.entries(result.headers).map(([key,value])=>`${key}: ${value}`).join('\r\n')}\r\n\r\n`);
      if (peerHead.length) socket.write(peerHead);
      if (head.length) peer.write(head);
      peer.pipe(socket); socket.pipe(peer);
      socket.on('error',()=>peer.destroy()); peer.on('error',()=>socket.destroy());
    });
    upstream.on('response',()=>socket.destroy()); upstream.on('error',()=>socket.destroy()); upstream.end();
  });
  // Bootstrap exposes exactly ONE public certificate. The CA private key is
  // never a route; compare the printed fingerprint before trusting this CA.
  const certificate = http.createServer(async (request,response) => {
    response.setHeader('Cache-Control','no-store');
    if (!allowed(request) || request.method !== 'GET' || request.url !== '/ca.cer') { response.writeHead(404).end(); return; }
    try {
      const publicCertificate = await readFile(resolve(directory,'tls/ca.cer'));
      response.writeHead(200,{ 'Content-Type':'application/x-x509-ca-cert', 'Content-Disposition':'attachment; filename="ASD-EASE-Local-CA.cer"' });
      response.end(publicCertificate);
    } catch { response.writeHead(503).end(); }
  });
  const listen = (server,port) => new Promise((yes,no) => { server.once('error',no); server.listen(port,bindHost,yes); });
  try { await listen(gateway,config.httpsPort); await listen(certificate,config.certificatePort); }
  catch(error) { gateway.close(); certificate.close(); throw error; }
  for (const server of [gateway,certificate]) server.on('connection', socket => { sockets.add(socket); socket.on('close',()=>sockets.delete(socket)); });
  let closing;
  return { gateway, certificate, close() {
    closing ??= Promise.all([gateway,certificate].map(server=>new Promise(done=> { server.close(done); server.closeAllConnections(); }))).then(()=>undefined);
    for (const socket of sockets) socket.destroy();
    return closing;
  } };
}
