"""Verify a clean source export without ignored credentials, raw or local artifacts.

Uses the installed Python environment, but installs Node dependencies from lock.
This is a source-export check on the current OS, not remote GitHub/Ubuntu CI.
Keeps isolated logs under backend/storage/local for review; never uploads files.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]


def run():
    target=ROOT/'backend/storage/local'/('source-verification-'+str(time.time_ns()))
    target.mkdir(parents=True)
    source=target/'source'
    names=subprocess.check_output(['git','ls-files','-z','--cached','--others','--exclude-standard'],cwd=ROOT).decode().split('\0')
    copied=[]
    for name in sorted(set(names)):
        path=ROOT/name
        if not name or not path.is_file() or path.suffix in {'.docx','.log'}:
            continue
        if not path.resolve().is_relative_to(ROOT.resolve()):
            raise ValueError('Source path outside workspace')
        destination=source/name
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,destination)
        copied.append(name)
    for forbidden in ['.env','ai/edge_firmware/include/network_config.h','raw_captures.jsonl',
                      'ai/models/shared-stress-study-final-refit-v1/model.joblib']:
        if (source/forbidden).exists():raise ValueError('Local-only file entered source export: '+forbidden)
    npm=shutil.which('npm.cmd' if os.name=='nt' else 'npm')
    commands=[('backend',[sys.executable,'-m','pytest','-q','--tb=short'],'backend'),
              ('ai',[sys.executable,'-m','pytest','-q','--tb=short'],'ai'),
              ('node-install',[npm,'ci','--ignore-scripts'],'frontend'),
              ('frontend',[npm,'test'],'frontend'),
              ('frontend-build',[npm,'run','build'],'frontend'),
              ('firmware-no-local-config',[sys.executable,'-m','platformio','run','-d','ai/edge_firmware',
                  '-e','esp32s3_supermini','-e','esp32s3_network_check','-e','esp32s3_serial_check'],'.'),
              ('protocol',[sys.executable,'scripts/check_firmware_protocol.py'],'.'),
              ('quality',[sys.executable,'scripts/check_measurement_quality.py'],'.'),
              ('shared-runtime',[sys.executable,'scripts/check_shared_runtime.py'],'.')]
    results=[]
    for name,command,folder in commands:
        started=time.monotonic()
        with (target/(name+'.log')).open('w',encoding='utf-8') as log:
            process=subprocess.run(command,cwd=source/folder,stdout=log,stderr=subprocess.STDOUT)
        result={'check':name,'exit_code':process.returncode,'seconds':round(time.monotonic()-started,3)}
        results.append(result)
        print(json.dumps(result),flush=True)
        (target/'report.json').write_text(json.dumps({'copied_files':len(copied),'checks':results},indent=2)+'\n')
        if process.returncode:raise SystemExit('Clean-source check failed: '+str(target/(name+'.log')))
    print('PASS clean source export: '+str(target),flush=True)


if __name__=='__main__':run()
