"""Incremental report projection; first read backfills, later reads scan new events only."""
import json
from datetime import timezone,datetime
from sqlalchemy import select,func
from app.db.models import Event,TelemetryHistory,AiReportEpisode,AiReportInference
from app.services.operational_store import read_record,write_record

def iso(value):return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).isoformat()

def update_index(db,device_id):
    state=read_record(db,'report_cursor',device_id,{ 'cursor':0,'active':None })
    query=(select(Event,TelemetryHistory).outerjoin(TelemetryHistory,Event.snapshot_id==TelemetryHistory.id)
           .where(Event.device_id==device_id,Event.id>state['cursor']).order_by(Event.id).execution_options(yield_per=500))
    changed=False
    for event,snapshot in db.execute(query):
        changed=True;state['cursor']=event.id
        if event.state!='ATTENTION' or event.probability is None:
            state['active']=None;continue
        scope=[event.session_id,*([snapshot.boot_id,snapshot.data_origin,snapshot.firmware_version,snapshot.model_version,snapshot.schema_version] if snapshot else [None]*5)]
        meta=json.loads(snapshot.payload_json).get('inference') if snapshot else None
        life=(meta or {}).get('lifecycle') or {}
        modern=life.get('version')==3
        if modern and life.get('measurement_state')!='READY':
            state['active']=None;continue
        scope.extend([meta.get('feature_version'),meta.get('policy_version')] if meta else [None,None])
        scope.extend([life.get('measurement_id'),life.get('tier')] if modern else [None,None])
        received=iso(event.created_at)
        elapsed=(datetime.fromisoformat(received)-datetime.fromisoformat(state.get('received',received))).total_seconds()
        delta=event.timestamp_ms-state.get('timestamp',event.timestamp_ms)
        continued=(state.get('active') is not None and snapshot is not None and snapshot.boot_id is not None and
                   scope==state.get('scope') and 0<=elapsed<=5 and 0<delta<=5000)
        episode=db.get(AiReportEpisode,state['active']) if continued else None
        if episode:
            data=json.loads(episode.payload_json)
            data.update(last_event_id=event.id,end_timestamp_ms=event.timestamp_ms,ended_at=received,
                        duration_ms=event.timestamp_ms-data['timestamp_ms'],record_count=data['record_count']+1,
                        probability=max(data['probability'],event.probability))
        else:
            data=dict(id=event.id,last_event_id=event.id,device_id=device_id,session_id=event.session_id,
                      boot_id=scope[1],data_origin=scope[2] or 'UNKNOWN',firmware_version=scope[3],model_version=scope[4],schema_version=scope[5],
                      state='ATTENTION',probability=event.probability,timestamp_ms=event.timestamp_ms,end_timestamp_ms=event.timestamp_ms,
                      created_at=received,ended_at=received,time_basis='backend_received_at',duration_ms=0,record_count=1,
                      inference_count=None,reason=None,history_available=snapshot is not None and snapshot.boot_id is not None)
            data.update(tier=life.get('tier') if modern else None,
                        measurement_id=life.get('measurement_id') if modern else None,
                        policy_version=meta.get('policy_version') if meta else None)
            episode=AiReportEpisode(id=event.id,device_id=device_id,latest_event_id=event.id,payload_json='{}');db.add(episode)
            db.flush()  # SessionLocal disables autoflush; subsequent events may continue this episode.
        if meta:
            sequence=meta['sequence']
            if sequence>0 and db.get(AiReportInference,(episode.id,sequence)) is None:
                db.add(AiReportInference(episode_id=episode.id,sequence=sequence))
                db.flush()
                data['inference_count']=(data['inference_count'] or 0)+1
        episode.latest_event_id=event.id;episode.payload_json=json.dumps(data,allow_nan=False)
        state.update(active=episode.id,scope=scope,received=received,timestamp=event.timestamp_ms)
    if changed:
        write_record(db,'report_cursor',device_id,state);db.flush()

def report_page(db,device_id,page,page_size):
    from app.services.transactions import write_transaction
    with write_transaction(db):update_index(db,device_id)
    query=select(AiReportEpisode).where(AiReportEpisode.device_id==device_id)
    total=db.scalar(select(func.count()).select_from(AiReportEpisode).where(AiReportEpisode.device_id==device_id))
    rows=db.scalars(query.order_by(AiReportEpisode.latest_event_id.desc()).offset((page-1)*page_size).limit(page_size)).all()
    return dict(items=[json.loads(row.payload_json) for row in rows],total=total,page=page,page_size=page_size)
