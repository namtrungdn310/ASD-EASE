"""Isolated durable DB/WS load test. Accelerated by default; --wall-clock is real time.

Uses SYNTHETIC packets and temporary storage, never a user's DB or Telegram.
This is not a physical ESP/network endurance or clinical accuracy test.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
from uuid import uuid4
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]


async def run(args,directory):
    from app.db.database import SessionLocal,engine
    from app.db.migrations import upgrade,backup_database,restore
    from app.db.models import TelemetryHistory
    from app.schemas.ingestion import InboundTelemetry
    from app.services.telemetry_service import persist_telemetry
    from app.services.report_index import report_page
    from app.services.websocket_manager import WebSocketManager
    from sqlalchemy import func,select
    import sqlite3
    upgrade(engine)
    manager=WebSocketManager()
    class Socket:
        def __init__(self,device):self.device=device;self.count=0;self.last=-1
        async def accept(self):pass
        async def send_json(self,payload):
            assert payload['device_id']==self.device and payload['timestamp_ms']>self.last
            self.last=payload['timestamp_ms'];self.count+=1
    sockets=[Socket(f'SYN-SOAK-{i}') for i in range(args.devices)]
    for socket in sockets:await manager.connect(socket,socket.device)
    latency=[];queue_max=0;started=time.monotonic()
    def save(payload):
        with SessionLocal() as db:
            persist_telemetry(db,InboundTelemetry.model_validate(payload).telemetry(),boot_id='SYN-BOOT')
    for second in range(args.seconds):
        for i,socket in enumerate(sockets):
            packet={'schema_version':'1.0','device_id':socket.device,'session_id':None,'timestamp_ms':second*1000,
                    'data_origin':'SYNTHETIC','hr_bpm':None if second%7==0 else 70+second%30,
                    'gsr':{'raw':1800+second%100,'delta':None},'movement':{'score':.1},
                    'signal_quality':{'ppg':0,'gsr':0,'imu':0},
                    'prediction':{'state':'ATTENTION' if second%20<10 else 'NORMAL','probability':.8 if second%20<10 else .2},
                    'firmware_version':'synthetic-load-test','model_version':'synthetic-test-only'}
            begin=time.perf_counter();await asyncio.to_thread(save,packet)
            await manager.broadcast(packet)
            queue_max=max(queue_max,max(q.qsize() for q in manager.queues.values()))
            await asyncio.sleep(0)
            latency.append((time.perf_counter()-begin)*1000)
        if second and second%600==0:print(f'Completed {second}s synthetic timeline',flush=True)
        if args.wall_clock:await asyncio.sleep(max(0,started+second+1-time.monotonic()))
    await asyncio.sleep(.05)
    with SessionLocal() as db:
        count=db.scalar(select(func.count()).select_from(TelemetryHistory))
        assert count==args.seconds*args.devices
        for socket in sockets:assert report_page(db,socket.device,1,10)['total']>0
    backup=backup_database(engine,5);restored=directory/'restored.db';restore(backup,restored)
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert db.execute('SELECT count(*) FROM telemetry_history').fetchone()[0]==count
    assert all(socket.count==args.seconds for socket in sockets)
    await manager.shutdown();engine.dispose()
    ordered=sorted(latency)
    report={'mode':'wall-clock' if args.wall_clock else 'accelerated-synthetic-timeline',
            'timeline_seconds':args.seconds,'devices':args.devices,'persisted_frames':count,
            'wall_seconds':time.monotonic()-started,'db_validate_ws_ms_p50':statistics.median(latency),
            'db_validate_ws_ms_p95':ordered[int(.95*len(ordered))],
            'db_validate_ws_ms_p99':ordered[int(.99*len(ordered))],
            'max_client_queue':queue_max,'restore_integrity':'ok','physical_esp_test':False}
    target=ROOT/'backend/storage/local/system-soak.json';target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds',type=int,default=7200);parser.add_argument('--devices',type=int,default=3)
    parser.add_argument('--wall-clock',action='store_true');args=parser.parse_args()
    if not 1<=args.devices<=16 or args.seconds<20:parser.error('devices 1..16; seconds >=20')
    with tempfile.TemporaryDirectory(prefix='asd-system-soak-') as temporary:
        directory=Path(temporary);registry=directory/'registry.json';registry.write_text('[]')
        os.environ.update(DATABASE_URL='sqlite:///'+(directory/'soak.db').as_posix(),
            DEVICE_REGISTRY_FILE=str(registry),MQTT_ENABLED='false',RAW_STORAGE_DIR=str(directory/'raw'),
            OPERATOR_TOKEN=uuid4().hex+uuid4().hex,COOKIE_SECRET=uuid4().hex+uuid4().hex,
            TELEGRAM_ENABLED='false')
        sys.path.insert(0,str(ROOT/'backend'))
        asyncio.run(run(args,directory))

if __name__=='__main__':main()
