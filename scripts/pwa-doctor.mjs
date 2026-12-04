import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url));
const local=join(root,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
if(!existsSync(local)){console.error('Cần .venv của dự án để kiểm tra PWA.');process.exitCode=1;}
else {
  const result=spawnSync(local,[join(root,'scripts/pwa_doctor.py')],{cwd:root,stdio:'inherit'});
  process.exitCode=result.status??1;
}
