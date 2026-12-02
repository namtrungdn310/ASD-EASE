"""Trạng thái vận hành bền; không lưu token rõ hoặc credential vào bản xuất."""
import json
from app.db.models import OperationalRecord, utc_now


def read_record(db, namespace, key, default=None):
    row = db.get(OperationalRecord, (namespace, key))
    return json.loads(row.payload_json) if row else default


def write_record(db, namespace, key, value):
    row = db.get(OperationalRecord, (namespace, key))
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if row:
        row.payload_json, row.updated_at = encoded, utc_now()
    else:
        db.add(OperationalRecord(namespace=namespace, key=key, payload_json=encoded))
