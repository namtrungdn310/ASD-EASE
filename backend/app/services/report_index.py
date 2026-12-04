"""Incremental report projection; first read backfills, later reads scan new events only."""
import json
from uuid import uuid4
from datetime import timezone,datetime
from sqlalchemy import select,func,delete
from fastapi import HTTPException
from app.db.models import Event,TelemetryHistory,AiReportEpisode,AiReportInference,OperationalRecord
from app.services.operational_store import read_record,write_record
from app.services.report_period import REPORT_TIMEZONE, ReportPeriod
from app.services.ai_report_service import inference_reason

INDEX_VERSION = 2


def reset_index(db, device_id):
    episodes = select(AiReportEpisode.id).where(AiReportEpisode.device_id == device_id)
    db.execute(delete(AiReportInference).where(AiReportInference.episode_id.in_(episodes)))
    db.execute(delete(AiReportEpisode).where(AiReportEpisode.device_id == device_id))
    db.execute(delete(OperationalRecord).where(OperationalRecord.namespace == 'report_cursor', OperationalRecord.key == device_id))
    db.flush()

def iso(value):return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).isoformat()

def update_index(db,device_id):
    state=read_record(db,'report_cursor',device_id,{ 'cursor':0,'active':None })
    rebuilding = state.get('version') != INDEX_VERSION
    if rebuilding:
        # Rebuild only the derived view once; immutable snapshots and labels stay intact.
        reset_index(db, device_id)
        state = {'cursor': 0, 'active': None, 'version': INDEX_VERSION}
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
        received_day = datetime.fromisoformat(received).astimezone(REPORT_TIMEZONE).date().isoformat()
        scope.append(received_day)
        elapsed=(datetime.fromisoformat(received)-datetime.fromisoformat(state.get('received',received))).total_seconds()
        delta=event.timestamp_ms-state.get('timestamp',event.timestamp_ms)
        continued=(state.get('active') is not None and snapshot is not None and snapshot.boot_id is not None and
                   scope==state.get('scope') and 0<=elapsed<=5 and 0<delta<=5000)
        episode=db.get(AiReportEpisode,state['active']) if continued else None
        if episode:
            data=json.loads(episode.payload_json)
            if event.probability >= data['probability']:
                data['peak_event_id'] = event.id
            data.update(last_event_id=event.id,end_timestamp_ms=event.timestamp_ms,ended_at=received,
                        duration_ms=event.timestamp_ms-data['timestamp_ms'],record_count=data['record_count']+1,
                        probability=max(data['probability'],event.probability))
        else:
            data=dict(id=event.id,last_event_id=event.id,device_id=device_id,session_id=event.session_id,
                      boot_id=scope[1],data_origin=scope[2] or 'UNKNOWN',firmware_version=scope[3],model_version=scope[4],schema_version=scope[5],
                      state='ATTENTION',probability=event.probability,timestamp_ms=event.timestamp_ms,end_timestamp_ms=event.timestamp_ms,
                      created_at=received,ended_at=received,time_basis='backend_received_at',duration_ms=0,record_count=1,
                      inference_count=None,reason=None,peak_event_id=event.id,history_available=snapshot is not None and snapshot.boot_id is not None)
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
    if changed or rebuilding:
        write_record(db,'report_cursor',device_id,state);db.flush()
    return state['cursor']

def period_conditions(period):
    if period is None:
        return []
    return [Event.created_at >= period.start, Event.created_at < period.end]


def episode_query(device_id, period=None):
    return select(AiReportEpisode).join(Event, Event.id == AiReportEpisode.id).where(
        AiReportEpisode.device_id == device_id, *period_conditions(period))


def report_page(db,device_id,page,page_size,period: ReportPeriod | None = None):
    from app.services.transactions import write_transaction
    with write_transaction(db):
        cutoff = update_index(db,device_id)
        query = episode_query(device_id, period)
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        rows = db.scalars(query.order_by(AiReportEpisode.latest_event_id.desc()).offset((page-1)*page_size).limit(page_size)).all()
        items = [json.loads(row.payload_json) for row in rows]
        # Lazily enrich old projections once; never rewrite measurement snapshots.
        for row, item in zip(rows, items):
            if not item.get('peak_event_id'):
                item['peak_event_id'] = db.scalar(select(Event.id).where(
                    Event.device_id == device_id, Event.id.between(item['id'], item['last_event_id']),
                    Event.state == 'ATTENTION', Event.probability == item['probability'])
                    .order_by(Event.id.desc()).limit(1))
                row.payload_json = json.dumps(item, allow_nan=False)
        # Reason and detail chart use the exact peak inference, not a later result.
        missing_ids = [item['peak_event_id'] for item in items if not item.get('reason') and item.get('peak_event_id')]
        if missing_ids:
            snapshots = db.execute(select(Event.id, Event.timestamp_ms, TelemetryHistory.payload_json)
                .join(TelemetryHistory, Event.snapshot_id == TelemetryHistory.id)
                .where(Event.device_id == device_id, Event.id.in_(missing_ids)))
            reasons = {event_id: (timestamp, inference_reason(json.loads(payload).get('inference')))
                       for event_id, timestamp, payload in snapshots}
            for item in items:
                if not item.get('reason'):
                    timestamp, reason = reasons.get(item.get('peak_event_id'), (None, None))
                    item['reason'] = reason
                    if reason:
                        item['reason_event_id'] = item['peak_event_id']
                        item['reason_timestamp_ms'] = timestamp
        revision = read_record(db, 'report_revision', device_id)
        if revision is None:
            revision = uuid4().hex
            write_record(db, 'report_revision', device_id, revision)
    return dict(items=items,total=total,page=page,page_size=page_size,through_event_id=cutoff,
                scope_revision=revision, period_kind=period.kind if period else None, period=period.value if period else None, timezone='Asia/Ho_Chi_Minh')


def clear_report_period(db, device_id, period: ReportPeriod | None, through_event_id: int, expected_count: int, scope_revision: str):
    from app.services.transactions import write_transaction
    with write_transaction(db):
        if read_record(db, 'report_revision', device_id) != scope_revision:
            raise HTTPException(409, 'REPORT_SCOPE_CHANGED')
        update_index(db, device_id)
        write_record(db, 'report_revision', device_id, uuid4().hex)
        selected = episode_query(device_id, period).where(AiReportEpisode.id <= through_event_id)
        count = db.scalar(select(func.count()).select_from(selected.subquery()))
        if count != expected_count:
            raise HTTPException(409, 'REPORT_SCOPE_CHANGED')
        # Cutoff protects observations arriving after the user opened confirmation.
        result = db.execute(delete(Event).where(Event.device_id == device_id, Event.id <= through_event_id,
            Event.state == 'ATTENTION', Event.probability.is_not(None), *period_conditions(period)))
        reset_index(db, device_id)
        update_index(db, device_id)
    return dict(ok=True, deleted_reports=count, deleted_packets=result.rowcount)
