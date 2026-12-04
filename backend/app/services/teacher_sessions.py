"""Phone labels/activity for existing scoped teacher sessions; no device fingerprint."""
import json
import time

from sqlalchemy import select

from app.db.models import OperationalRecord


def client_label(user_agent: str) -> str:
    ua = user_agent[:1024].lower()
    device = 'iPhone' if 'iphone' in ua else 'iPad' if 'ipad' in ua else 'Android' if 'android' in ua else 'Trình duyệt'
    browser = 'Edge' if 'edg' in ua else 'Firefox' if ('firefox' in ua or 'fxios' in ua) else 'Chrome' if ('chrome' in ua or 'crios' in ua) else 'Safari' if 'safari' in ua else None
    return f'{device} · {browser}' if browser else device


def display_name(value, key):
    return value.get('display_name') or value.get('client_label') or f'Điện thoại {key[:6]}'


def session_list(db, device_id=None, *, push_enabled=False, now=None):
    now = time.time() if now is None else now
    records = db.scalars(select(OperationalRecord).where(
        OperationalRecord.namespace.in_(['teacher_session', 'push_subscription']))).all()
    sessions, subscriptions = [], []
    for record in records:
        value = json.loads(record.payload_json)
        if record.namespace == 'teacher_session':
            sessions.append((record.key, value))
        else:
            subscriptions.append(value)
    result = []
    for key, value in sessions:
        if value['revoked']:
            continue
        if device_id is not None and device_id not in value['devices']:
            continue
        status = 'expired' if value['expires_at'] <= now else 'active'
        registered = status == 'active' and any(
            s.get('owner') == 'teacher:' + key and s.get('expires_at', 0) > now
            and set(s.get('devices', [])) <= set(value['devices'])
            and (device_id is None or device_id in s.get('devices', [])) for s in subscriptions)
        # Explicit allowlist: never return cookies, endpoint URLs or push keys.
        result.append({'session_id': key, 'display_name': display_name(value, key),
            'client_label': value.get('client_label'), 'devices': value['devices'],
            'created_at': value.get('created_at'), 'last_seen_at': value.get('last_seen_at'),
            'expires_at': value['expires_at'], 'revoked': value['revoked'], 'status': status,
            'notification_status': 'unavailable' if not push_enabled else 'registered' if registered else 'not_registered'})
    return sorted(result, key=lambda item: (item['status'] != 'active', -(item['last_seen_at'] or item['created_at'] or 0), item['session_id']))
