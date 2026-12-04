"""Web Push bền, tách khỏi MQTT; chỉ gửi cảnh báo LIVE_AI đã lưu."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import time
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import func, select
from app.db.models import OperationalRecord
from app.services.async_work import owned_worker
from app.services.operational_store import read_record, write_record
from app.services.transactions import write_transaction

SUBSCRIPTIONS = "push_subscription"
OUTBOX = "push_outbox"
TERMINAL = {"SENT", "FAILED", "UNKNOWN", "EXPIRED", "CANCELLED"}


def endpoint_id(endpoint):
    return hashlib.sha256(endpoint.encode()).hexdigest()


def validate_endpoint(endpoint):
    try:
        parsed = urlsplit(endpoint)
        host = (parsed.hostname or "").lower()
        allowed = host in {"fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com"} or host.endswith(".push.services.mozilla.com")
        valid = (parsed.scheme == 'https' and allowed and parsed.port in (None, 443)
                 and parsed.username is None and parsed.password is None and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(422, "PUSH_ENDPOINT_NOT_ALLOWED")


def validate_keys(keys):
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        auth = base64.urlsafe_b64decode(keys["auth"] + "=" * (-len(keys["auth"]) % 4))
        key = base64.urlsafe_b64decode(keys["p256dh"] + "=" * (-len(keys["p256dh"]) % 4))
        if len(auth) != 16 or len(key) != 65 or key[0] != 4:
            raise ValueError()
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "PUSH_KEYS_INVALID") from None


class WebPushService:
    def __init__(self, settings, session_factory, *, clock=time.time, sender=None):
        self.settings, self.sessions, self.clock = settings, session_factory, clock
        self.sender = sender or self._send
        self.task = None
        self.public_key = ""
        if settings.web_push_enabled:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            key = serialization.load_pem_private_key(settings.web_push_private_key_file.read_bytes(), password=None)
            if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
                raise ValueError("VAPID phải dùng khóa EC P-256")
            encoded = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            self.public_key = base64.urlsafe_b64encode(encoded).rstrip(b"=").decode()

    def config(self):
        return {"enabled": self.settings.web_push_enabled, "public_key": self.public_key,
                "public_origin": self.settings.pwa_public_origin}

    def _owner_valid(self, db, subscription):
        owner = subscription["owner"]
        if subscription["expires_at"] <= self.clock():
            return False
        if owner.startswith("teacher:"):
            session = read_record(db, "teacher_session", owner[8:])
            return bool(session and not session["revoked"] and session["expires_at"] > self.clock()
                        and set(subscription["devices"]) <= set(session["devices"]))
        expected = "operator:" + endpoint_id(self.settings.operator_token.get_secret_value())
        return owner == expected

    def register(self, owner, expires_at, endpoint, keys, devices):
        if not self.settings.web_push_enabled:
            raise HTTPException(503, "WEB_PUSH_NOT_CONFIGURED")
        validate_endpoint(endpoint); validate_keys(keys)
        key = endpoint_id(endpoint)
        with self.sessions() as db, write_transaction(db):
            previous = read_record(db, SUBSCRIPTIONS, key)
            if previous and previous["owner"] != owner and self._owner_valid(db, previous):
                raise HTTPException(409, "PUSH_SUBSCRIPTION_OTHER_SESSION")
            active = db.scalars(select(OperationalRecord).where(OperationalRecord.namespace == SUBSCRIPTIONS)).all()
            if not previous and len(active) >= 200:
                # Reclaim expired sessions before enforcing a bounded registry.
                for row in active:
                    if not self._owner_valid(db, json.loads(row.payload_json)):
                        db.delete(row)
                db.flush()
                if db.scalar(select(func.count()).select_from(OperationalRecord).where(OperationalRecord.namespace == SUBSCRIPTIONS)) >= 200:
                    raise HTTPException(409, "PUSH_SUBSCRIPTION_LIMIT")
            generation = endpoint_id(json.dumps(keys, sort_keys=True) + owner)
            write_record(db, SUBSCRIPTIONS, key, {"owner": owner, "endpoint": endpoint, "keys": keys,
                "devices": sorted(set(devices)), "generation": generation,
                "expires_at": min(expires_at, self.clock() + self.settings.teacher_session_seconds)})
        return {"subscribed": True}

    def status(self, owner, endpoint):
        with self.sessions() as db:
            row = read_record(db, SUBSCRIPTIONS, endpoint_id(endpoint))
            return {"subscribed": bool(row and row["owner"] == owner and self._owner_valid(db, row)),
                    "device_ids": row["devices"] if row and row["owner"] == owner else []}

    def unsubscribe(self, owner, endpoint):
        with self.sessions() as db, write_transaction(db):
            row = db.get(OperationalRecord, (SUBSCRIPTIONS, endpoint_id(endpoint)))
            if row and json.loads(row.payload_json)["owner"] == owner:
                db.delete(row)
        return {"subscribed": False}

    def queue_alert(self, db, alert):
        """Called inside the SAME transaction that first commits the alert."""
        if not self.settings.web_push_enabled or alert.get("source") != "LIVE_AI" or alert.get("acknowledged"):
            return
        now = self.clock()
        rows = db.scalars(select(OperationalRecord).where(OperationalRecord.namespace == SUBSCRIPTIONS)).all()
        for row in rows:
            subscription = json.loads(row.payload_json)
            if alert["device_id"] not in subscription["devices"] or not self._owner_valid(db, subscription):
                continue
            key = endpoint_id(alert["alert_id"] + ":" + row.key + ":" + subscription["generation"])
            if read_record(db, OUTBOX, key):
                continue
            write_record(db, OUTBOX, key, {"alert_id": alert["alert_id"], "device_id": alert["device_id"],
                "subscription_id": row.key, "generation": subscription["generation"],
                "created_at": now, "expires_at": now + self.settings.web_push_ttl_seconds,
                "next_at": now, "attempts": 0, "state": "PENDING", "error": None})

    def _send(self, subscription, payload, ttl):
        from pywebpush import webpush
        import requests
        # A push provider must not redirect the backend to an arbitrary URL.
        with requests.Session() as session:
            session.max_redirects = 0
            return webpush(subscription_info={"endpoint": subscription["endpoint"], "keys": subscription["keys"]},
                data=json.dumps(payload, ensure_ascii=False), vapid_private_key=str(self.settings.web_push_private_key_file),
                vapid_claims={"sub": self.settings.web_push_subject}, ttl=ttl, timeout=5,
                headers={"Urgency": "high", "Topic": endpoint_id(payload["alert_id"])[:32]}, requests_session=session)

    def deliver_once(self):
        now = self.clock()
        with self.sessions() as db:
            keys = [row.key for row in db.scalars(select(OperationalRecord).where(OperationalRecord.namespace == OUTBOX)).all()
                    if (value := json.loads(row.payload_json))["state"] in {"PENDING", "SENDING"} and value["next_at"] <= now]
        for key in keys[:16]:
            now = self.clock()
            with self.sessions() as db, write_transaction(db):
                job = read_record(db, OUTBOX, key)
                if not job or job["state"] not in {"PENDING", "SENDING"}:
                    continue
                subscription = read_record(db, SUBSCRIPTIONS, job["subscription_id"])
                alert = read_record(db, "teacher_alert", job["alert_id"])
                if job["state"] == "SENDING":
                    job.update(state="UNKNOWN", error="RESTART_DURING_SEND")
                elif job["expires_at"] <= now:
                    job.update(state="EXPIRED")
                elif not subscription or not self._owner_valid(db, subscription) or job['device_id'] not in subscription['devices'] or subscription["generation"] != job["generation"] or not alert or alert.get("acknowledged") or alert.get("student_calmed"):
                    job.update(state="CANCELLED")
                else:
                    validate_endpoint(subscription["endpoint"])
                    job.update(state="SENDING", attempts=job["attempts"] + 1)
                write_record(db, OUTBOX, key, job)
            if job["state"] != "SENDING":
                continue
            payload = {"version": 1, "alert_id": job["alert_id"], "device_id": job["device_id"],
                "title": "ASD-EASE · Căng thẳng mức cao",
                "body": f"Thiết bị {job['device_id']} cần giáo viên quan sát và hỗ trợ.",
                "expires_at": int(job["expires_at"] * 1000)}
            state, error, next_at, gone = "SENT", None, now, False
            try:
                ttl = int(job['expires_at'] - self.clock())
                if ttl < 1:
                    with self.sessions() as db, write_transaction(db):
                        job.update(state='EXPIRED')
                        write_record(db, OUTBOX, key, job)
                    continue
                response = self.sender(subscription, payload, ttl)
                status = response.status_code
                if status in (404, 410):
                    state, error, gone = "CANCELLED", "SUBSCRIPTION_GONE", True
                elif status == 429 or status >= 500:
                    state = "PENDING" if job["attempts"] < 3 else "FAILED"
                    error, next_at = "PROVIDER_UNAVAILABLE", self.clock() + 2 ** job["attempts"]
                elif not 200 <= status < 300:
                    state, error = "FAILED", "PROVIDER_REJECTED"
            except Exception as failure:
                response = getattr(failure, "response", None)
                status = getattr(response, "status_code", 0)
                if status in (404, 410):
                    state, error, gone = "CANCELLED", "SUBSCRIPTION_GONE", True
                elif status == 429 or status >= 500:
                    state = "PENDING" if job["attempts"] < 3 else "FAILED"
                    error, next_at = "PROVIDER_UNAVAILABLE", self.clock() + 2 ** job["attempts"]
                elif status:
                    state, error = "FAILED", "PROVIDER_REJECTED"
                else:
                    state, error = "UNKNOWN", "DELIVERY_UNCONFIRMED"
            with self.sessions() as db, write_transaction(db):
                job.update(state=state, error=error, next_at=next_at)
                write_record(db, OUTBOX, key, job)
                if gone:
                    row = db.get(OperationalRecord, (SUBSCRIPTIONS, job["subscription_id"]))
                    if row and json.loads(row.payload_json)["generation"] == job["generation"]:
                        db.delete(row)
        # Bound retained receipts; no measurement or alert history is deleted.
        with self.sessions() as db, write_transaction(db):
            for row in db.scalars(select(OperationalRecord).where(OperationalRecord.namespace == OUTBOX)).all():
                value = json.loads(row.payload_json)
                if value["state"] in TERMINAL and value["created_at"] < now - 86400:
                    db.delete(row)

    def start(self):
        if self.settings.web_push_enabled:
            self.task = asyncio.create_task(self._run())

    async def _run(self):
        while True:
            try:
                await owned_worker(self.deliver_once)
            except asyncio.CancelledError:
                raise
            except Exception:
                # No endpoint, subscription key or provider response in logs.
                import logging
                logging.getLogger(__name__).warning("Web Push tạm gián đoạn; hàng chờ vẫn được giữ")
            await asyncio.sleep(1)

    async def shutdown(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
