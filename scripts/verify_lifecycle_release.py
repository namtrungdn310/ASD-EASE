"""Reproducible checks for the reconciled runtime; never flashes or contacts a real teacher."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'backend/storage/local/lifecycle-release'

def checks():
    python=sys.executable;npm=shutil.which('npm.cmd') or shutil.which('npm') or 'npm'
    node=shutil.which('node') or 'node'
    entries=[('backend',ROOT/'backend',[python,'-m','pytest','-q']),
             ('ai',ROOT/'ai',[python,'-m','pytest','-q']),
             ('frontend',ROOT/'frontend',[npm,'test']),
             ('launcher',ROOT,[node,'--test','scripts/dev-firmware.test.mjs']),
             ('frontend-build',ROOT/'frontend',[npm,'run','build'])]
    for script,arguments in [
        ('.github/scripts/check-firmware-headers.py',[]),
        ('scripts/check_edge_ai_integration.py',[]),
        ('scripts/check_feature_pipeline.py',['--report',str(OUTPUT/'feature-parity.json')]),
        ('scripts/check_hr_filter_recovery.py',[]),('scripts/check_shared_runtime.py',[]),
        ('scripts/check_selected_shared_model.py',[]),
        ('scripts/check_alert_policy.py',[]),('scripts/check_ppg_acquisition.py',[]),
        ('scripts/test_capture_ppg_trace.py',[]),('scripts/check_sensor_drivers.py',[]),
        ('scripts/check_measurement_quality.py',[]),('scripts/check_raw_recorder.py',[]),
        ('scripts/check_ppg_hybrid_driver.py',[]),('scripts/check_ppg_hybrid_driver.py',['--tracker']),
        ('scripts/check_firmware_protocol.py',[]),('.github/scripts/check-mock-transport.py',[]),
        ('scripts/check_mqtt_integration.py',[]),('scripts/check_mqtt_integration.py',['--native-firmware']),
        ('scripts/audit_hardening_release.py',[])]:
        name=Path(script).stem+('-tracker' if '--tracker'in arguments else '-native' if '--native-firmware'in arguments else '')
        entries.append((name,ROOT,[python,script,*arguments]))
    entries.append(('firmware-profiles',ROOT,[python,'-m','platformio','run','-d','ai/edge_firmware',
        '-e','esp32s3_supermini','-e','esp32s3_network_check','-e','esp32s3_serial_check',
        '-e','esp32s3_hr_tracker','-e','esp32s3_shared_check','-e','esp32s3_legacy_model','-e','esp32s3_shared_v1']))
    return entries

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--only',nargs='*');args=parser.parse_args()
    OUTPUT.mkdir(parents=True,exist_ok=True)
    report={'started_at':datetime.now(timezone.utc).isoformat(),'checks':[],
            'physical_esp':False,'browser_visual':False,'real_telegram':False}
    for name,cwd,command in checks():
        if args.only and name not in args.only:continue
        print('RUN '+name,flush=True);started=time.monotonic()
        with (OUTPUT/(name+'.log')).open('w',encoding='utf-8') as log:
            try:result=subprocess.run(command,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,timeout=1800)
            except subprocess.TimeoutExpired:
                code=-1
            else:code=result.returncode
        record={'name':name,'status':'PASS' if code==0 else 'FAIL','exit_code':code,
                'wall_seconds':round(time.monotonic()-started,3),'log':name+'.log'}
        report['checks'].append(record)
        (OUTPUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(f"{record['status']} {name} ({record['wall_seconds']}s)",flush=True)
    report['completed_at']=datetime.now(timezone.utc).isoformat()
    report['software_checks_passed']=all(r['status']=='PASS' for r in report['checks'])
    (OUTPUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return 0 if report['software_checks_passed'] else 1

if __name__=='__main__':raise SystemExit(main())
