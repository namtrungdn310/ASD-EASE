"""Read-only physical DEVICE endurance from committed telemetry history.

No credentials or raw waveform are exported. The already-running backend must
receive the real board. WebSocket/browser checks are separate; this does not
pretend to measure publish-to-paint latency or clinical accuracy.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]
QUERY='''
import json,sys
from sqlalchemy import select,create_engine
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.models import TelemetryHistory as H
engine=create_engine(get_settings().database_url)
with Session(engine) as db:
    query=select(H).where(H.device_id==sys.argv[1],H.data_origin=='DEVICE',H.firmware_version==sys.argv[2])
    if sys.argv[3]:query=query.where(H.session_id==sys.argv[3])
    latest=db.scalar(query.order_by(H.id.desc()).limit(1))
    if latest is None:print(json.dumps({'rows':[]}))
    else:
        rows=db.scalars(query.where(H.session_id==latest.session_id,H.id>int(sys.argv[4])).order_by(H.id)).all()
        print(json.dumps({'session_id':latest.session_id,'rows':[{'id':r.id,'at':r.received_at.isoformat(),
            'timestamp_ms':r.timestamp_ms,'model':r.model_version} for r in rows]}))
engine.dispose()
'''


def run(args):
    target=ROOT/'backend/storage/local/device-endurance.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    session='';cursor=0;count=0;first=last=None;previous_device_time=None
    gaps=[];started=time.monotonic();last_progress=0;failure=None;worst_gap_at=None
    try:
        while time.monotonic()-started<args.wait_seconds:
            process=subprocess.run(['docker','exec',args.container,'python','-c',QUERY,
                args.device,args.firmware,session,str(cursor)],capture_output=True,text=True,timeout=20)
            if process.returncode:raise RuntimeError('Backend history query failed')
            result=json.loads(process.stdout)
            session=result.get('session_id',session)
            for row in result['rows']:
                if row['model']!=args.model:raise ValueError('Model changed during endurance scope')
                at=datetime.fromisoformat(row['at'])
                observed=(at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at).timestamp()
                if previous_device_time is not None and row['timestamp_ms']<=previous_device_time:
                    raise ValueError('Device timeline reversed within session')
                if last is not None:
                    gap=observed-last
                    if gap>max(gaps,default=0):
                        worst_gap_at=datetime.fromtimestamp(observed,timezone.utc).isoformat()
                    gaps.append(gap)
                if first is None:first=observed
                last=observed;previous_device_time=row['timestamp_ms'];cursor=row['id'];count+=1
            elapsed=last-first if first is not None else 0
            ordered=sorted(gaps)
            report={'status':'RUNNING','device_id':args.device,'firmware':args.firmware,'model':args.model,
                'physical_device':True,'duration_seconds':elapsed,'committed_frames':count,
                'max_received_gap_seconds':max(gaps,default=0),
                'received_gap_p95_seconds':ordered[int(.95*len(ordered))] if ordered else None,
                'received_gap_p99_seconds':ordered[int(.99*len(ordered))] if ordered else None,
                'minimum_seconds':args.minimum_seconds,'browser_render_verified':False,
                'minimum_duration_reached':elapsed>=args.minimum_seconds,
                'max_gap_at_utc':worst_gap_at,'allowed_received_gap_seconds':5,
                'end_reason':None,
                'error':None,'query_wall_seconds':time.monotonic()-started}
            if elapsed>=args.minimum_seconds or (args.fail_fast and max(gaps,default=0)>5):
                fresh=last is not None and -5<=time.time()-last<=15
                report['status']='PASS' if elapsed>=args.minimum_seconds and fresh and count>=.9*elapsed and max(gaps,default=0)<=5 else 'FAIL'
                report['end_reason']='EXCESSIVE_RECEIVED_GAP' if max(gaps,default=0)>5 else 'DURATION_REACHED'
            target.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
            if report['status']!='RUNNING':
                print(json.dumps(report),flush=True)
                if report['status']!='PASS':raise SystemExit('Physical history has missing/late data')
                return
            if time.monotonic()-last_progress>=60:
                print(json.dumps({'device_seconds':round(elapsed,1),'frames':count,'status':'RUNNING'}),flush=True)
                last_progress=time.monotonic()
            time.sleep(5)
        failure='WAIT_DEADLINE_REACHED'
    except Exception as error:
        failure=type(error).__name__
    report=json.loads(target.read_text()) if target.exists() else {}
    report.update(status='INCOMPLETE',error=failure)
    target.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    raise SystemExit('Physical endurance incomplete: '+str(failure))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container',default='asd-ease-esp32-trung-backend-1')
    parser.add_argument('--device',default='ESP32-001')
    parser.add_argument('--firmware',default='0.5.3-shared32-rr')
    active_manifest=json.loads((ROOT/'ai/edge_firmware/include/model_generated_shared_active.json').read_text())
    parser.add_argument('--model',default=active_manifest['model_version'])
    parser.add_argument('--minimum-seconds',type=int,default=7200)
    parser.add_argument('--wait-seconds',type=int,default=7500)
    parser.add_argument('--fail-fast',action='store_true',help='Stop with FAIL after an already observed gap above 5s; never counts as a completed 2h pass')
    run(parser.parse_args())
