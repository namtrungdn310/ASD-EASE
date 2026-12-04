"""Báo cáo từ quan sát đã lưu; không suy số đo/lý do/mã suy luận từ xác suất."""
import json
from datetime import timezone

from fastapi import HTTPException
from sqlalchemy import select

from app.db.models import Event, TelemetryHistory
from app.schemas.inference import InferenceExplanation


def inference_reason(metadata):
    """Chỉ diễn giải đóng góp được lưu cùng lần suy luận; không đoán từ biểu đồ."""
    if not isinstance(metadata, dict):
        return None
    if metadata.get('explanation') is not None:
        try:
            explanation = InferenceExplanation.model_validate(metadata['explanation'])
            probability = metadata.get('raw_probability')
            if (metadata.get('feature_version') != 'shared-stress-1hz-v1' or
                    not isinstance(probability, (int, float)) or isinstance(probability, bool) or
                    not 0 <= probability <= 1 or abs(explanation.probability() - probability) > .0001):
                return None
            contributions = sorted([
                (explanation.hr, 'nhóm nhịp tim'), (explanation.gsr, 'nhóm điện da'),
                (explanation.motion, 'nhóm gia tốc'),
                (explanation.availability, 'độ phủ và điền bù dữ liệu'),
            ], key=lambda item: item[0], reverse=True)
            strongest = contributions[0][0]
            positive = [label for effect, label in contributions
                        if effect > .000001 and effect >= strongest * .2][:2]
            if positive:
                return 'Đóng góp tăng điểm: ' + ' và '.join(positive) + '.'
            return 'Điểm dự đoán không tăng từ các nhóm đặc trưng.'
        except (ValueError, TypeError):
            return None
    # Các mã PARTIAL/MULTISENSOR chỉ mô tả dữ liệu, không giải thích cảnh báo.
    if metadata.get('feature_version') != 'edge-features-v1':
        return None
    return {
        'REPEATED_IMPACT': 'Ghi nhận chuyển động lặp lại.',
        'QUIET_HAND_GUARD': 'Đã áp dụng điều chỉnh khi tay ít chuyển động.',
    }.get(metadata.get('reason_code'))


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def event_history(db, device_id, event_id):
    event = db.get(Event, event_id)
    if event is None or event.device_id != device_id or event.state != "ATTENTION":
        raise HTTPException(404, "REPORT_NOT_FOUND")
    snapshot = db.get(TelemetryHistory, event.snapshot_id) if event.snapshot_id is not None else None
    result = {"event_id": event_id, "device_id": device_id, "session_id": event.session_id,
              "boot_id": snapshot.boot_id if snapshot else None,
              "data_origin": snapshot.data_origin if snapshot else "UNKNOWN",
              "model_version": snapshot.model_version if snapshot else None,
              "firmware_version": snapshot.firmware_version if snapshot else None,
              "window_start_ms": max(0, event.timestamp_ms - 60000), "window_end_ms": event.timestamp_ms,
              "window_kind": "observation_context", "model_window_known": False,
              "reason": None, "inference_id": None, "truncated": False,
              "status": "unavailable", "items": []}
    if snapshot is None or snapshot.boot_id is None:
        return result
    metadata=json.loads(snapshot.payload_json).get('inference')
    if metadata:
        result['reason'] = inference_reason(metadata)
        result['inference_id']=f"{snapshot.boot_id}:{metadata['sequence']}"
        result['inference_metadata']=metadata
        life=metadata.get('lifecycle')
        if life and life.get('version')==3:result['measurement_id']=life['measurement_id']
        if life and metadata['feature_version']=='shared-stress-1hz-v1' and metadata['sequence']>0:
            end=event.timestamp_ms-(life['observed_at_boot_ms']-life['window_end_boot_ms'])
            if end>=60000:
                result.update(window_start_ms=end-60000,window_end_ms=end,
                              window_kind='model_snapshot_1hz',model_window_known=True)
        # Đây vẫn là context snapshot 1 Hz, không nhận là đầy đủ đầu vào đa tần số.
    h = TelemetryHistory
    # Đọc tối đa 1000 gói, đúng scope; không lấy dữ liệu nhận sau sự kiện để lấp đoạn trước.
    query = (select(h).where(h.device_id == device_id, h.stream_key == snapshot.stream_key,
                            h.firmware_version == snapshot.firmware_version, h.model_version == snapshot.model_version,
                            h.schema_version == snapshot.schema_version,
                            h.timestamp_ms.between(result["window_start_ms"], result["window_end_ms"]),
                            h.id <= snapshot.id)
             .order_by(h.timestamp_ms.desc()).limit(1001))
    if result['model_window_known']:
        query=query.where(h.timestamp_ms<result['window_end_ms'])
    rows = db.scalars(query).all()
    result["truncated"] = len(rows) > 1000
    result["items"] = [{"id": r.id, "received_at": utc(r.received_at), "telemetry": json.loads(r.payload_json)}
                       for r in reversed(rows[:1000])]
    result["status"] = "available"
    return result
