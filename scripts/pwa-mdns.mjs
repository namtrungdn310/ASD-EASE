import { spawn } from 'node:child_process';
import { join } from 'node:path';

export function startMdns({executable,prefix=[],root,config,onFailure=console.error}) {
  return new Promise((yes,no)=>{
    const child=spawn(executable,[...prefix,join(root,'scripts/pwa_mdns.py'),'--hostname',config.hostname,
      '--address',config.bindAddress??config.host,'--port',String(config.httpsPort)],{cwd:root,stdio:['pipe','pipe','pipe']});
    let ready=false,buffer='',errorText='',closing;
    const timer=setTimeout(()=>{child.kill();no(Error('mDNS chưa sẵn sàng sau 8 giây.'));},8000);
    child.stderr.on('data',data=>{errorText=(errorText+data).slice(-1500);});
    child.stdout.on('data',data=>{
      buffer+=data;
      const lines=buffer.split('\n');buffer=lines.pop();
      for(const line of lines) {
        let info;try{info=JSON.parse(line);}catch{continue;}
        if(info.status==='ready' && !ready){ready=true;clearTimeout(timer);yes({
          close(){
            closing??=new Promise(done=>{
              if(child.exitCode!==null){done();return;}
              const kill=setTimeout(()=>child.kill(),2500);kill.unref();
              child.once('close',()=>{clearTimeout(kill);done();});
              child.stdin.on('error',()=>{});child.stdin.end('stop\n');
            });return closing;
          },
        });}
      }
    });
    child.on('error',()=>{clearTimeout(timer);no(Error('Chưa mở được tiến trình mDNS.'));});
    child.on('close',code=>{clearTimeout(timer);if(!ready)no(Error(errorText.trim()||'mDNS chưa khởi động. Cài scripts/requirements-local.txt.'));
      else if(!closing)onFailure('mDNS đã dừng; tên LAN có thể không truy cập được. '+errorText.trim());});
  });
}
