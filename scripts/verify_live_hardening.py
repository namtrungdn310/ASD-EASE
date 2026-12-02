"""Verify the local dev cookie→WS path with DEVICE frames and optional real reset.

Serial is diagnostic only. The data path remains ESP→Wi-Fi→MQTT→BE→WS.
Stores local evidence only, never prints credentials or raw browser cookies.
"""
import argparse
import asyncio
import json
from pathlib import Path
import re
import threading
import time
import httpx
import websockets

ROOT=Path(__file__).resolve().parents[1]


async def verify(args):
    serial_lines=[];serial_timed=[];stopped=threading.Event();serial_error=[]
    def diagnostics():
        if not args.port:return
        import serial
        port=serial.Serial(port=None,baudrate=115200,timeout=.2)
        port.dtr=port.rts=False;port.port=args.port
        try:
            port.open()
            while not stopped.is_set():
                line=port.readline().decode('utf-8',errors='replace').strip()
                if line.startswith(('[AI-EDGE]','[AI-TIMING]','[NET]','[NET-LINK]','[IMU-DAQ]','[PPG-DAQ]')):
                    serial_lines.append(line)
                    serial_timed.append((time.monotonic(),line))
        except (OSError,serial.SerialException) as error:serial_error.append(type(error).__name__)
        finally:port.close()
    thread=threading.Thread(target=diagnostics,daemon=True);thread.start()
    frames=[];received=[];reset=None;started=time.monotonic();failure=None
    try:
        async with httpx.AsyncClient(timeout=8,headers={'Origin':'http://localhost:5173'}) as client:
            response=await client.post('http://localhost:5173/__local/session',headers={'Origin':'http://localhost:5173'})
            response.raise_for_status();assert response.json()['authenticated'] is True
            # This is the dev bridge's intended HttpOnly cookie flow, not a token
            # embedded in JS. Do not print the cookie or local credential file.
            cookie='; '.join(f'{item.name}={item.value}' for item in client.cookies.jar)
            base=f'http://localhost:{args.backend_port}/api/v1'
            health=await client.get(base+'/health/ready');health.raise_for_status()
            print('Dev authentication and DB readiness: PASS',flush=True)
            async with websockets.connect(f'ws://localhost:{args.backend_port}/api/v1/ws/live?device_id={args.device}',
                    origin='http://localhost:5173',additional_headers={'Cookie':cookie}) as ws:
                next_ping=0
                while time.monotonic()-started<args.seconds:
                    if time.monotonic()>=next_ping:
                        await ws.send('ping');next_ping=time.monotonic()+5
                    try:wire=await asyncio.wait_for(ws.recv(),timeout=2)
                    except asyncio.TimeoutError:continue
                    if wire=='pong':continue
                    packet=json.loads(wire)
                    assert packet['device_id']==args.device and packet['data_origin']=='DEVICE'
                    frames.append(packet)
                    received.append(time.monotonic())
                    if len(frames)==1:
                        print('First DEVICE frame: '+packet['firmware_version']+' / '+packet['model_version'],flush=True)
                        if args.reset:
                            result=await client.post(base+f'/devices/{args.device}/ai-reset')
                            result.raise_for_status();reset=result.json()
                    if reset and reset['status']=='PENDING':
                        result=await client.get(base+f'/devices/{args.device}/ai-reset/'+reset['command_id'])
                        result.raise_for_status();reset=result.json()
                        if reset['status']!='PENDING':print('Real AI reset status: '+reset['status'],flush=True)
    except Exception as error:
        failure=type(error).__name__  # Never print a URL/token/cookie from an exception.
    finally:
        stopped.set();thread.join(timeout=2)
    timings=[int(re.search(r'maxUs=(\d+)',line)[1]) for line in serial_lines if line.startswith('[AI-TIMING]')]
    metadata=[p['inference'] for p in frames if p.get('inference')]
    counters=[]
    for observed,line in serial_timed:
        match=re.search(r'samples=(\d+)/(\d+)/(\d+)',line)
        if match:counters.append((observed,tuple(map(int,match.groups()))))
    rates=None
    if len(counters)>=2 and counters[-1][0]>counters[0][0]:
        duration=counters[-1][0]-counters[0][0]
        if all(end>=begin for begin,end in zip(counters[0][1],counters[-1][1])):
            rates={name:(end-begin)/duration for name,begin,end in zip(('ppg','imu','gsr'),counters[0][1],counters[-1][1])}
    heaps=[int(m[1]) for line in serial_lines if (m:=re.search(r'heapMin=(\d+)',line))]
    gaps=[int(m[1]) for line in serial_lines if (m:=re.search(r'loopGap=(\d+)',line))]
    report={'device_id':args.device,'frames':len(frames),'elapsed_seconds':time.monotonic()-started,
            'firmware_versions':sorted({p['firmware_version'] for p in frames}),
            'model_versions':sorted({p['model_version'] for p in frames}),
            'inference_sequences':sorted({m['sequence'] for m in metadata}),
            'lifecycle_frames':sum(bool(m.get('lifecycle')) for m in metadata),
            'hr_frames':sum(p['hr_bpm'] is not None for p in frames),
            'gsr_frames':sum(p['gsr']['raw'] is not None for p in frames),
            'imu_frames':sum(p['movement'].get('acceleration') is not None for p in frames),
            'reset_status':reset['status'] if reset else 'NOT_REQUESTED',
            'esp_max_update_us':max(timings) if timings else None,'serial_error':serial_error,
            'requested_seconds':args.seconds,'error':failure,
            'first_frame_wait_seconds':received[0]-started if received else None,
            'max_receive_gap_seconds':max((b-a for a,b in zip(received,received[1:])),default=None),
            'tail_without_frame_seconds':time.monotonic()-received[-1] if received else None,
            'observed_sample_rates_hz':rates,'min_free_heap_bytes':min(heaps) if heaps else None,
            'max_sensing_loop_gap_ms':max(gaps) if gaps else None,
            'browser_render_verified':False,'clinical_accuracy_claim':False}
    target=ROOT/'backend/storage/local/live-hardening';target.mkdir(parents=True,exist_ok=True)
    stamp=str(time.time_ns())
    (target/(stamp+'-summary.json')).write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (target/(stamp+'-frames.jsonl')).write_text(''.join(json.dumps(p)+'\n' for p in frames),encoding='utf-8')
    (target/(stamp+'-diagnostics.log')).write_text('\n'.join(serial_lines),encoding='utf-8')
    print(json.dumps(report),flush=True)
    if failure:raise SystemExit('Verification interrupted: '+failure+'; partial evidence preserved locally')
    if not frames:raise SystemExit('No DEVICE frames; see local diagnostics, do not mark hardware PASS')
    if args.reset and report['reset_status']!='APPLIED':raise SystemExit('Real reset not acknowledged')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds',type=int,default=80);parser.add_argument('--device',default='ESP32-001')
    parser.add_argument('--backend-port',type=int,default=8002);parser.add_argument('--port',default='')
    parser.add_argument('--reset',action='store_true');args=parser.parse_args()
    asyncio.run(verify(args))
