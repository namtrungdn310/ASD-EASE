"""Bộ đánh giá cảnh báo căng thẳng mức cao (10 giây liên tục) gửi về điện thoại giáo viên."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import time
from typing import Literal
import uuid
from functools import wraps
from threading import RLock

import httpx
from app.services.async_work import owned_worker

from app.schemas.telemetry import Telemetry

logger = logging.getLogger(__name__)

StressTier = Literal["NONE", "MODERATE", "HIGH"]

MODERATE_ENTER_THRESHOLD = 0.80
HIGH_ENTER_THRESHOLD = 0.90
HIGH_EXIT_TO_MODERATE_MAX = 0.85
NORMAL_EXIT_MAX = 0.65

DEFAULT_HIGH_HOLD_MS = 10_000
DEFAULT_COOLDOWN_MS = 120_000
LIVE_GAP_SECONDS = 5.0
MAX_RECENT_ALERTS = 25

def serialized(method):
    @wraps(method)
    def guarded(self,*args,**kwargs):
        with self._state_lock:return method(self,*args,**kwargs)
    return guarded


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def evaluate_stress_tier(
    prev_tier: StressTier,
    state: str,
    probability: float | None,
) -> StressTier:
    """Máy trạng thái 3 mức có trễ (Hysteresis) đồng nhất AI - Backend - Frontend:
    - NORMAL (NONE): <80% giữ NONE | 80%..89.9% -> MODERATE | >=90% -> HIGH
    - MODERATE (VỪA): <=65% -> NONE | 65.1%..89.9% giữ MODERATE | >=90% -> HIGH
    - HIGH (CAO): <=65% -> NONE | 65.1%..85% -> MODERATE | >85% giữ HIGH
    """
    if state not in ("NORMAL", "ATTENTION"):
        return "NONE"
    if probability is None or not math.isfinite(probability):
        return "MODERATE" if state == "ATTENTION" else "NONE"

    prob = float(probability)
    if prev_tier == "NONE":
        if prob >= HIGH_ENTER_THRESHOLD:
            return "HIGH"
        if prob >= MODERATE_ENTER_THRESHOLD:
            return "MODERATE"
        return "NONE"
    if prev_tier == "MODERATE":
        if prob >= HIGH_ENTER_THRESHOLD:
            return "HIGH"
        if prob <= NORMAL_EXIT_MAX:
            return "NONE"
        return "MODERATE"
    if prev_tier == "HIGH":
        if prob <= NORMAL_EXIT_MAX:
            return "NONE"
        if prob <= HIGH_EXIT_TO_MODERATE_MAX:
            return "MODERATE"
        return "HIGH"
    return "NONE"


def mask_bot_token(token: str) -> str:
    cleaned = token.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 10:
        return "***"
    return f"{cleaned[:6]}...{cleaned[-4:]}"


@dataclass
class TeacherAlertItem:
    alert_id: str
    device_id: str
    session_id: str | None
    source: Literal["LIVE_AI", "TEST"]
    triggered_at: str
    timestamp_ms: int
    probability: float
    hold_seconds: float
    hr_bpm: float | None
    gsr_raw: int | None
    movement_level: str | None
    current_tier: StressTier = "HIGH"
    student_calmed: bool = False
    acknowledged: bool = False
    acknowledged_at: str | None = None
    acknowledged_by: str | None = None
    note: str | None = None
    telegram_sent: bool = False
    delivery_status: str = "CREATED"
    delivery_attempts: int = 0
    delivery_error: str | None = None
    revision_ns: int = 0
    measurement_id: str | None = None
    boot_id: str | None = None
    model_version: str | None = None
    feature_version: str | None = None
    policy_version: str | None = None
    peak_probability: float | None = None
    peak_at: str | None = None
    peak_timestamp_ms: int | None = None

    def to_dict(self) -> dict:
        return {
            "alert_id": self.alert_id,
            "device_id": self.device_id,
            "session_id": self.session_id,
            "source": self.source,
            "triggered_at": self.triggered_at,
            "timestamp_ms": self.timestamp_ms,
            "probability": round(self.probability, 4),
            "peak_probability": round(self.peak_probability if self.peak_probability is not None else self.probability, 4),
            "peak_at": self.peak_at or self.triggered_at,
            "peak_timestamp_ms": self.peak_timestamp_ms if self.peak_timestamp_ms is not None else self.timestamp_ms,
            "hold_seconds": round(self.hold_seconds, 1),
            "hr_bpm": round(self.hr_bpm, 1) if self.hr_bpm is not None else None,
            "gsr_raw": self.gsr_raw,
            "movement_level": self.movement_level,
            "current_tier": self.current_tier,
            "student_calmed": self.student_calmed,
            "acknowledged": self.acknowledged,
            "acknowledged_at": self.acknowledged_at,
            "acknowledged_by": self.acknowledged_by,
            "note": self.note,
            "telegram_sent": self.telegram_sent,
            "delivery_status": self.delivery_status,
            "delivery_attempts": self.delivery_attempts,
            "delivery_error": self.delivery_error,
            "measurement_id":self.measurement_id,"boot_id":self.boot_id,
            "model_version":self.model_version,"feature_version":self.feature_version,"policy_version":self.policy_version,
        }


@dataclass
class DeviceAlertTracker:
    device_id: str
    stress_tier: StressTier = "NONE"
    state: str = "UNCERTAIN"
    probability: float | None = None
    high_since_ms: int | None = None
    high_hold_ms: int = 0
    episode_triggered: bool = False
    last_alert_ts_ms: int | None = None
    snoozed_until_epoch: float | None = None
    hr_bpm: float | None = None
    gsr_raw: int | None = None
    movement_level: str | None = None
    session_id: str | None = None
    last_timestamp_ms: int | None = None
    updated_at: str | None = None
    active_alert: TeacherAlertItem | None = None
    boot_id: str | None = None
    data_origin: str = "DEVICE"
    last_seen_epoch: float | None = None
    last_seen_monotonic: float | None = None
    last_alert_epoch: float | None = None
    revision_ns: int = 0
    measurement_id: str | None = None
    last_inference_sequence: int = 0
    first_high_evaluated_boot_ms: int | None = None
    first_high_window_end_boot_ms: int | None = None
    last_high_window_end_boot_ms: int | None = None
    confirmed_high_results: int = 0
    model_version: str | None = None
    feature_version: str | None = None
    policy_version: str | None = None

    def high_evidence_confirmed(self, hold_threshold_ms: int) -> bool:
        return (self.confirmed_high_results >= 2
                and self.first_high_window_end_boot_ms is not None
                and self.last_high_window_end_boot_ms is not None
                and self.last_high_window_end_boot_ms - self.first_high_window_end_boot_ms >= hold_threshold_ms)

    def to_dict(self, hold_threshold_ms: int, cooldown_ms: int, *, now_epoch=None, now_monotonic=None) -> dict:
        now = time.time() if now_epoch is None else now_epoch
        monotonic=time.monotonic() if now_monotonic is None else now_monotonic
        snooze_remaining = (
            max(0, int(round(self.snoozed_until_epoch - now)))
            if self.snoozed_until_epoch and self.snoozed_until_epoch > now
            else 0
        )
        return {
            "device_id": self.device_id,
            "state": self.state,
            "stress_tier": self.stress_tier,
            "probability": round(self.probability, 4) if self.probability is not None else None,
            "high_hold_ms": self.high_hold_ms,
            "high_hold_seconds": (self.high_hold_ms // 100) / 10.0,
            "hold_threshold_ms": hold_threshold_ms,
            "hold_threshold_seconds": round(hold_threshold_ms / 1000.0, 1),
            "cooldown_seconds": round(cooldown_ms / 1000.0, 0),
            "snooze_remaining_seconds": snooze_remaining,
            "hr_bpm": round(self.hr_bpm, 1) if self.hr_bpm is not None else None,
            "gsr_raw": self.gsr_raw,
            "movement_level": self.movement_level,
            "session_id": self.session_id,
            "last_timestamp_ms": self.last_timestamp_ms,
            "updated_at": self.updated_at,
            "active_alert": self.active_alert.to_dict() if self.active_alert else None,
            "measurement_id": self.measurement_id,
            "model_version":self.model_version,"feature_version":self.feature_version,"policy_version":self.policy_version,
            "last_inference_sequence": self.last_inference_sequence,
            "confirmed_high_results": self.confirmed_high_results,
            "confirmation_pending": self.stress_tier == 'HIGH' and (not self.high_evidence_confirmed(hold_threshold_ms) or self.high_hold_ms<hold_threshold_ms),
            "last_seen_epoch": self.last_seen_epoch,
            "fresh": self.last_seen_monotonic is not None and 0<=monotonic-self.last_seen_monotonic<=LIVE_GAP_SECONDS,
        }


class TeacherAlertManager:
    def __init__(
        self,
        *,
        hold_threshold_ms: int = DEFAULT_HIGH_HOLD_MS,
        cooldown_ms: int = DEFAULT_COOLDOWN_MS,
        config_path: Path | None = None,
        clock=None,
    ) -> None:
        self.hold_threshold_ms = hold_threshold_ms
        self.cooldown_ms = cooldown_ms
        self._config_path = config_path or Path("./storage/local/telegram-alert.json")
        self._trackers: dict[str, DeviceAlertTracker] = {}
        self._recent_alerts: list[TeacherAlertItem] = []
        self._unacknowledged_alerts: dict[str, TeacherAlertItem] = {}
        self._telegram_loaded = False
        self._telegram_enabled = True
        self._telegram_bot_token = ""
        self._telegram_chat_id = ""
        self._background_tasks: set[asyncio.Task] = set()
        self._session_factory = None
        self._web_push = None
        self._clock = clock or time.time
        self._monotonic=clock or time.monotonic
        self._state_lock=RLock()
        self._defer_persistence = False
        self._pending_records = {}
        self._deferred_deliveries = []
        self._inbox = None
        self._consumer = None
        self.observation_drops = 0
        self.persistence_error = None

    def start(self):
        self._inbox = asyncio.Queue(maxsize=64)
        self._consumer = asyncio.create_task(self._consume())

    def enqueue(self, telemetry, boot_id):
        if self._inbox is None: return
        if self._inbox.full():
            old, _ = self._inbox.get_nowait()
            self._inbox.task_done()
            # Reset continuity on loss, but never wait for SQLite on ingest.
            self._defer_persistence = True
            try:
                self.reset_device(old.device_id)
            finally:
                self._defer_persistence = False
            self.observation_drops += 1
        self._inbox.put_nowait((telemetry, boot_id))

    def _commit_records(self, records):
        if not self._session_factory: return
        from app.services.operational_store import read_record, write_record
        from app.services.transactions import write_transaction
        with self._session_factory() as db:
            with write_transaction(db):
                for (namespace, key), value in records.items():
                    previous = read_record(db, namespace, key, {})
                    if previous.get("revision_ns", 0) > value.get("revision_ns", 0): continue
                    if namespace == "teacher_alert" and previous.get("acknowledged"):
                        value = {**value, **{k: previous[k] for k in ("acknowledged", "acknowledged_at", "acknowledged_by", "note")}}
                    write_record(db, namespace, key, value)
                    if namespace == "teacher_alert" and not previous and self._web_push is not None:
                        self._web_push.queue_alert(db, value)

    def bind_web_push(self, service):
        self._web_push = service

    async def _consume(self):
        while True:
            telemetry, boot_id = await self._inbox.get()
            records = {}
            try:
                self._defer_persistence = True
                await self.observe_telemetry(telemetry, boot_id=boot_id)
                self._defer_persistence = False
                records = self._pending_records
                self._pending_records = {}
                await owned_worker(self._commit_records, records)
                pending, self._deferred_deliveries = self._deferred_deliveries, []
                for item in pending: self._schedule_telegram(item)
                self.persistence_error = None
            except asyncio.CancelledError:
                raise
            except Exception:
                for key, value in records.items():
                    if self._pending_records.get(key, {}).get("revision_ns", 0) < value.get("revision_ns", 0):
                        self._pending_records[key] = value
                self.persistence_error = "ALERT_STORAGE_UNAVAILABLE"
                logger.exception("Không ghi được trạng thái cảnh báo; giữ bản chờ, không chặn live")
            finally:
                self._defer_persistence = False
                self._inbox.task_done()

    def bind_storage(self, session_factory):
        from sqlalchemy import select
        from app.db.models import OperationalRecord
        self._session_factory = session_factory
        self._trackers.clear()
        self._recent_alerts.clear()
        self._unacknowledged_alerts.clear()
        self._pending_records.clear()
        self._deferred_deliveries.clear()
        with session_factory() as db:
            rows = db.scalars(select(OperationalRecord).where(OperationalRecord.namespace.in_(["alert_tracker", "teacher_alert"]))).all()
            items = {}
            for row in rows:
                data = json.loads(row.payload_json)
                if row.namespace == "teacher_alert":
                    item = TeacherAlertItem(**data)
                    if item.delivery_status in {"SENDING", "QUEUED"}:
                        item.delivery_status, item.delivery_error = "UNKNOWN", "RESTART_DURING_DELIVERY"
                    items[item.alert_id] = item
                    if item.source == 'LIVE_AI' and not item.acknowledged:
                        self._unacknowledged_alerts[item.alert_id] = item
            self._recent_alerts = sorted(items.values(), key=lambda a: a.triggered_at, reverse=True)[:MAX_RECENT_ALERTS]
            for row in rows:
                if row.namespace == "alert_tracker":
                    data = json.loads(row.payload_json)
                    active = data.pop("active_alert", None)
                    tracker = DeviceAlertTracker(**data)
                    tracker.active_alert = items.get(active["alert_id"]) if active else None
                    # Không tính thời gian backend ngừng hoạt động thành HIGH liên tục.
                    tracker.high_since_ms, tracker.high_hold_ms = None, 0
                    tracker.first_high_evaluated_boot_ms=None
                    tracker.first_high_window_end_boot_ms=None
                    tracker.last_high_window_end_boot_ms=None
                    tracker.confirmed_high_results=0
                    tracker.last_seen_monotonic=None
                    self._trackers[tracker.device_id] = tracker

    def _records(self, tracker=None, item=None):
        records = {}
        if tracker:
            tracker.revision_ns = time.time_ns()
            records[("alert_tracker", tracker.device_id)] = asdict(tracker)
        if item:
            item.revision_ns = time.time_ns()
            records[("teacher_alert", item.alert_id)] = asdict(item)
        return records

    def _persist(self, tracker=None, item=None):
        if self._session_factory is None: return
        records = self._records(tracker, item)
        if self._defer_persistence:
            self._pending_records.update(records)
        else:
            self._commit_records(records)

    async def _persist_async(self, item):
        if self._session_factory is None:
            return True
        records = self._records(item=item)
        try:
            await owned_worker(self._commit_records, records)
            return True
        except Exception:
            # Retain the immutable record for the consumer's next storage retry.
            for key, value in records.items():
                if self._pending_records.get(key, {}).get('revision_ns', 0) < value['revision_ns']:
                    self._pending_records[key] = value
            self.persistence_error = 'ALERT_STORAGE_UNAVAILABLE'
            logger.exception('Chưa lưu được trạng thái gửi cảnh báo')
            return False

    @serialized
    def find_alert(self, alert_id):
        if alert_id in self._unacknowledged_alerts:
            return self._unacknowledged_alerts[alert_id]
        for item in self._recent_alerts:
            if item.alert_id == alert_id: return item
        if self._session_factory:
            from app.services.operational_store import read_record
            with self._session_factory() as db:
                data = read_record(db, "teacher_alert", alert_id)
            if data: return TeacherAlertItem(**data)
        return None

    def _ensure_telegram_loaded(self) -> None:
        if self._telegram_loaded:
            return
        self._telegram_loaded = True
        env_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        env_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if env_token and env_chat:
            self._telegram_bot_token = env_token
            self._telegram_chat_id = env_chat
            self._telegram_enabled = True
            return
        if self._config_path.is_file():
            try:
                data = json.loads(self._config_path.read_text(encoding="utf-8"))
                self._telegram_bot_token = str(data.get("bot_token", "")).strip()
                self._telegram_chat_id = str(data.get("chat_id", "")).strip()
                self._telegram_enabled = bool(data.get("enabled", True))
            except (OSError, ValueError):
                logger.warning("Không đọc được cấu hình Telegram local; bỏ qua.")

    def telegram_status(self) -> dict:
        self._ensure_telegram_loaded()
        configured = bool(self._telegram_bot_token and self._telegram_chat_id)
        return {
            "configured": configured,
            "enabled": bool(self._telegram_enabled and configured),
            "chat_id": self._telegram_chat_id if configured else "",
            "masked_token": mask_bot_token(self._telegram_bot_token) if configured else "",
        }

    def configure_telegram(
        self,
        *,
        bot_token: str | None = None,
        chat_id: str | None = None,
        enabled: bool = True,
    ) -> dict:
        self._ensure_telegram_loaded()
        if bot_token is not None:
            cleaned = bot_token.strip()
            # Cho phép giữ nguyên token cũ nếu UI gửi rỗng khi chỉ bật/tắt hoặc đổi chat_id
            if cleaned or not enabled:
                self._telegram_bot_token = cleaned
        if chat_id is not None:
            self._telegram_chat_id = chat_id.strip()
        self._telegram_enabled = bool(enabled)
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            self._config_path.write_text(
                json.dumps(
                    {
                        "bot_token": self._telegram_bot_token,
                        "chat_id": self._telegram_chat_id,
                        "enabled": self._telegram_enabled,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except OSError:
            logger.warning("Không lưu được file cấu hình Telegram local; giữ trong bộ nhớ.")
        return self.telegram_status()

    def _tracker(self, device_id: str) -> DeviceAlertTracker:
        tracker = self._trackers.get(device_id)
        if tracker is None:
            tracker = DeviceAlertTracker(device_id=device_id)
            self._trackers[device_id] = tracker
        return tracker

    @serialized
    def reset_device(self, device_id: str) -> None:
        tracker = self._trackers.get(device_id)
        if tracker is None:
            return
        tracker.stress_tier = "NONE"
        tracker.state = "CALIBRATING"
        tracker.probability = None
        tracker.high_since_ms = None
        tracker.high_hold_ms = 0
        tracker.first_high_evaluated_boot_ms=None
        tracker.first_high_window_end_boot_ms=None
        tracker.last_high_window_end_boot_ms=None
        tracker.confirmed_high_results=0
        tracker.episode_triggered = False
        if tracker.active_alert and tracker.active_alert.acknowledged:
            tracker.active_alert = None
        self._persist(tracker=tracker)

    def clear_all_for_tests(self) -> None:
        self._trackers.clear()
        self._recent_alerts.clear()
        self._unacknowledged_alerts.clear()

    async def observe_telemetry(self, telemetry: Telemetry, *, boot_id=None) -> TeacherAlertItem | None:
        if self._session_factory is None:
            return self._observe_telemetry(telemetry,boot_id=boot_id)
        result=await owned_worker(self._observe_telemetry,telemetry,boot_id=boot_id)
        if result and not self._defer_persistence:self._schedule_telegram(result)
        return result

    @serialized
    def _observe_telemetry(self, telemetry: Telemetry, *, boot_id=None) -> TeacherAlertItem | None:
        if telemetry.data_origin.value != "DEVICE": return None
        tracker = self._tracker(telemetry.device_id)
        state = telemetry.prediction.state.value
        prob = telemetry.prediction.probability
        ts_ms = int(telemetry.timestamp_ms)
        now_epoch = self._clock()
        now_monotonic=self._monotonic()
        inference=getattr(telemetry,'inference',None)
        lifecycle=getattr(inference,'lifecycle',None)
        measurement_id=getattr(lifecycle,'measurement_id',None)
        modern=lifecycle is not None and lifecycle.version==3
        versions=(telemetry.model_version,getattr(inference,'feature_version',None),getattr(inference,'policy_version',None))
        same_scope = (tracker.session_id, tracker.boot_id,tracker.measurement_id,tracker.model_version,tracker.feature_version,tracker.policy_version) == (telemetry.session_id, boot_id,measurement_id,*versions)
        if modern and same_scope and inference.sequence<tracker.last_inference_sequence:
            return None
        if same_scope and tracker.last_timestamp_ms is not None and ts_ms <= tracker.last_timestamp_ms:
            return None
        gap = tracker.last_timestamp_ms is not None and (
            ts_ms - tracker.last_timestamp_ms > LIVE_GAP_SECONDS*1000 or
            (tracker.last_seen_monotonic is not None and now_monotonic-tracker.last_seen_monotonic>LIVE_GAP_SECONDS))
        if not same_scope or gap:
            tracker.high_since_ms, tracker.high_hold_ms = None, 0
            tracker.stress_tier = "NONE"
            tracker.episode_triggered = False
            tracker.first_high_evaluated_boot_ms=None
            tracker.first_high_window_end_boot_ms=None
            tracker.last_high_window_end_boot_ms=None
            tracker.confirmed_high_results=0
            if not same_scope and tracker.active_alert and tracker.active_alert.acknowledged:tracker.active_alert=None
            if not same_scope: tracker.last_inference_sequence=0
        tracker.measurement_id=measurement_id
        tracker.boot_id = boot_id
        tracker.model_version,tracker.feature_version,tracker.policy_version=versions
        active_matches=tracker.active_alert is not None and (
            tracker.active_alert.session_id,tracker.active_alert.boot_id,tracker.active_alert.measurement_id,
            tracker.active_alert.model_version,tracker.active_alert.feature_version,tracker.active_alert.policy_version)==(
            telemetry.session_id,boot_id,measurement_id,*versions)
        tracker.last_seen_epoch = now_epoch
        tracker.last_seen_monotonic=now_monotonic

        # Nếu quay ngược thời gian (khởi động lại thiết bị / phiên mới), reset mốc giữ
        if tracker.last_timestamp_ms is not None and ts_ms < tracker.last_timestamp_ms:
            tracker.stress_tier = "NONE"
            tracker.high_since_ms = None
            tracker.high_hold_ms = 0
            tracker.episode_triggered = False
            tracker.last_alert_ts_ms = None

        next_tier = evaluate_stress_tier(tracker.stress_tier, state, prob)
        if lifecycle is not None:
            next_tier=lifecycle.tier if state in {'NORMAL','ATTENTION'} else 'NONE'

        tracker.state = state
        tracker.probability = prob
        tracker.hr_bpm = telemetry.hr_bpm
        tracker.gsr_raw = telemetry.gsr.raw if telemetry.gsr else None
        mv_score = telemetry.movement.score if telemetry.movement else None
        if mv_score is None:
            tracker.movement_level = None
        elif mv_score >= 0.60:
            tracker.movement_level = "HIGH"
        elif mv_score >= 0.25:
            tracker.movement_level = "MEDIUM"
        else:
            tracker.movement_level = "LOW"
        tracker.session_id = telemetry.session_id
        tracker.last_timestamp_ms = ts_ms
        tracker.updated_at = utc_now_iso()
        previous_sequence=tracker.last_inference_sequence
        if modern:
            tracker.last_inference_sequence=max(previous_sequence,inference.sequence)
        new_inference=modern and inference.sequence>previous_sequence
        skipped_inference=modern and previous_sequence>0 and inference.sequence>previous_sequence+1

        created_alert: TeacherAlertItem | None = None

        if lifecycle is not None and getattr(lifecycle, 'grace_remaining_ms', 0):
            # Held probabilities during a contact/HR grace period are not new
            # evidence of sustained HIGH. Keep existing alerts, restart the
            # continuous-HIGH hold only after actual measurement resumes.
            tracker.stress_tier = next_tier
            tracker.high_since_ms = None
            tracker.high_hold_ms = 0
            tracker.first_high_evaluated_boot_ms=None
            tracker.first_high_window_end_boot_ms=None
            tracker.last_high_window_end_boot_ms=None
            tracker.confirmed_high_results=0
            self._persist(tracker, tracker.active_alert)
            return None

        if next_tier != "HIGH":
            tracker.stress_tier = next_tier
            tracker.high_since_ms = None
            tracker.high_hold_ms = 0
            tracker.episode_triggered = False
            tracker.first_high_evaluated_boot_ms=None
            tracker.first_high_window_end_boot_ms=None
            tracker.last_high_window_end_boot_ms=None
            tracker.confirmed_high_results=0
            if active_matches:
                tracker.active_alert.current_tier = next_tier
                tracker.active_alert.student_calmed = state == 'NORMAL' and next_tier == "NONE"
                if tracker.active_alert.acknowledged:
                    tracker.active_alert = None
            self._persist(tracker, tracker.active_alert)
            return None

        if modern and skipped_inference:
            tracker.high_since_ms=None
            tracker.first_high_evaluated_boot_ms=None
            tracker.first_high_window_end_boot_ms=None
            tracker.last_high_window_end_boot_ms=None
            tracker.confirmed_high_results=0
        if modern and (lifecycle.measurement_state!='READY' or
                lifecycle.observed_at_boot_ms-inference.evaluated_at_boot_ms>15000):
            tracker.high_since_ms=None;tracker.high_hold_ms=0
            tracker.first_high_evaluated_boot_ms=None;tracker.confirmed_high_results=0
            tracker.first_high_window_end_boot_ms=None
            tracker.last_high_window_end_boot_ms=None
            self._persist(tracker,tracker.active_alert)
            return None
        if modern and tracker.first_high_evaluated_boot_ms is None and not new_inference:
            tracker.stress_tier='HIGH';tracker.high_hold_ms=0
            self._persist(tracker,tracker.active_alert)
            return None
        if tracker.stress_tier != "HIGH" or tracker.high_since_ms is None:
            tracker.stress_tier = "HIGH"
            tracker.high_since_ms = ts_ms
            tracker.high_hold_ms = 0
            if modern:
                tracker.first_high_evaluated_boot_ms=inference.evaluated_at_boot_ms
                tracker.first_high_window_end_boot_ms=lifecycle.window_end_boot_ms
                tracker.last_high_window_end_boot_ms=lifecycle.window_end_boot_ms
                tracker.confirmed_high_results=1
                tracker.high_since_ms=max(0,ts_ms-(lifecycle.observed_at_boot_ms-inference.evaluated_at_boot_ms))
                tracker.high_hold_ms=max(0,ts_ms-tracker.high_since_ms)
        else:
            tracker.high_hold_ms = max(0, ts_ms - tracker.high_since_ms)
            if modern and new_inference:
                tracker.confirmed_high_results+=1
                tracker.last_high_window_end_boot_ms=lifecycle.window_end_boot_ms

        if active_matches:
            # Only a newer AI result in this continuous episode can move its
            # peak. Repeated telemetry, grace and another measurement cannot.
            alert = tracker.active_alert
            if (alert.current_tier == "HIGH" and (new_inference or not modern)
                    and prob is not None and ts_ms > (alert.peak_timestamp_ms if alert.peak_timestamp_ms is not None else alert.timestamp_ms)
                    and prob > (alert.peak_probability if alert.peak_probability is not None else alert.probability)):
                alert.peak_probability = float(prob)
                alert.peak_at = utc_now_iso()
                alert.peak_timestamp_ms = ts_ms
            tracker.active_alert.current_tier = "HIGH"
            tracker.active_alert.student_calmed = False

        # The 10 s feature-window stride is authoritative for distinct evidence.
        # Computation timestamps may differ by a few ms due to scheduling jitter.
        # Retain confirmation on repeated telemetry once the second real result
        # arrives; a packet just before the hold deadline must not force a third.
        confirmed = not modern or tracker.high_evidence_confirmed(self.hold_threshold_ms)
        if tracker.high_hold_ms >= self.hold_threshold_ms and confirmed and not tracker.episode_triggered:
            snoozed = (
                tracker.snoozed_until_epoch is not None
                and now_epoch < tracker.snoozed_until_epoch
            )
            cooldown_ok = (
                tracker.last_alert_epoch is None or
                (now_epoch - tracker.last_alert_epoch) * 1000 >= self.cooldown_ms
            )
            has_unacked_live = (
                tracker.active_alert is not None
                and active_matches
                and not tracker.active_alert.acknowledged
                and tracker.active_alert.source == "LIVE_AI"
            )
            if cooldown_ok and not snoozed and not has_unacked_live:
                created_alert = self._record_alert(
                    tracker=tracker,
                    source="LIVE_AI",
                    ts_ms=ts_ms,
                    prob=float(prob) if prob is not None else HIGH_ENTER_THRESHOLD,
                    hold_seconds=tracker.high_hold_ms / 1000.0,
                )
                tracker.episode_triggered = True
                tracker.last_alert_ts_ms = ts_ms
                tracker.last_alert_epoch = now_epoch
                self._schedule_telegram(created_alert)

        self._persist(tracker, created_alert or tracker.active_alert)
        return created_alert

    def _record_alert(
        self,
        *,
        tracker: DeviceAlertTracker,
        source: Literal["LIVE_AI", "TEST"],
        ts_ms: int,
        prob: float,
        hold_seconds: float,
    ) -> TeacherAlertItem:
        item = TeacherAlertItem(
            alert_id=uuid.uuid4().hex[:12],
            device_id=tracker.device_id,
            session_id=tracker.session_id,
            source=source,
            triggered_at=utc_now_iso(),
            timestamp_ms=ts_ms,
            probability=prob,
            hold_seconds=hold_seconds,
            hr_bpm=tracker.hr_bpm,
            gsr_raw=tracker.gsr_raw,
            movement_level=tracker.movement_level,
            current_tier="HIGH" if source == "TEST" else tracker.stress_tier,
            student_calmed=False,
            measurement_id=tracker.measurement_id,boot_id=tracker.boot_id,
            model_version=tracker.model_version,feature_version=tracker.feature_version,policy_version=tracker.policy_version,
        )
        item.peak_probability = prob
        item.peak_at = item.triggered_at
        item.peak_timestamp_ms = ts_ms
        tracker.active_alert = item
        if source == 'LIVE_AI':
            self._unacknowledged_alerts[item.alert_id] = item
        self._recent_alerts.insert(0, item)
        if len(self._recent_alerts) > MAX_RECENT_ALERTS:
            del self._recent_alerts[MAX_RECENT_ALERTS:]
        self._persist(tracker, item)
        return item

    async def trigger_test_alert(self, device_id: str) -> TeacherAlertItem:
        tracker = self._tracker(device_id)
        ts_ms = tracker.last_timestamp_ms or int(time.time() * 1000)
        prob = (
            tracker.probability
            if tracker.probability is not None and tracker.probability >= HIGH_ENTER_THRESHOLD
            else 0.94
        )
        item = self._record_alert(
            tracker=tracker,
            source="TEST",
            ts_ms=ts_ms,
            prob=prob,
            hold_seconds=self.hold_threshold_ms / 1000.0,
        )
        await self._send_telegram_if_configured(item)
        return item

    @serialized
    def acknowledge_alert(
        self,
        alert_id: str,
        *,
        acknowledged_by: str = "Giáo viên",
        note: str | None = None,
    ) -> TeacherAlertItem | None:
        target: TeacherAlertItem | None = self.find_alert(alert_id)
        for item in self._recent_alerts:
            if item.alert_id == alert_id:
                target = item
                break
        if target is None:
            for tracker in self._trackers.values():
                if tracker.active_alert and tracker.active_alert.alert_id == alert_id:
                    target = tracker.active_alert
                    break
        if target is None:
            return None
        previous_ack = {key: getattr(target, key) for key in ('acknowledged', 'acknowledged_at', 'acknowledged_by', 'note')}
        tracker = self._trackers.get(target.device_id)
        previous_active = tracker.active_alert if tracker else None
        if not target.acknowledged:
            target.acknowledged = True
            target.acknowledged_at = utc_now_iso()
            target.acknowledged_by = acknowledged_by.strip() or "Giáo viên"
            if note:
                target.note = note.strip()[:200]
        if tracker and tracker.active_alert and tracker.active_alert.alert_id == alert_id:
            if target.source == "TEST" or tracker.stress_tier != "HIGH":
                tracker.active_alert = None
        # API acknowledgment must be durable before its response, even while
        # the observation consumer is gathering a deferred write batch.
        try:
            self._commit_records(self._records(tracker,target))
        except Exception:
            for key, value in previous_ack.items():
                setattr(target, key, value)
            if tracker:
                tracker.active_alert = previous_active
            raise
        self._unacknowledged_alerts.pop(target.alert_id, None)
        return target

    @serialized
    def snooze_device(self, device_id: str, minutes: int = 3) -> dict:
        bounded = max(1, min(15, int(minutes)))
        tracker = self._tracker(device_id)
        tracker.snoozed_until_epoch = time.time() + bounded * 60
        if tracker.active_alert and not tracker.active_alert.acknowledged:
            self.acknowledge_alert(
                tracker.active_alert.alert_id,
                acknowledged_by="Giáo viên",
                note=f"Đã ghi nhận & tạm hoãn chuông {bounded} phút",
            )
        self._commit_records(self._records(tracker,tracker.active_alert))
        return tracker.to_dict(self.hold_threshold_ms, self.cooldown_ms,now_epoch=self._clock(),now_monotonic=self._monotonic())

    @serialized
    def status_snapshot(self, device_id: str | None = None) -> dict:
        if device_id:
            tracker = self._tracker(device_id)
            recent = [a.to_dict() for a in self._recent_alerts if a.device_id == device_id][:10]
            pending = max((a for a in self._unacknowledged_alerts.values()
                           if a.device_id == device_id and not a.acknowledged),
                          key=lambda a: a.triggered_at, default=None)
            return {
                "tracker": tracker.to_dict(self.hold_threshold_ms, self.cooldown_ms,now_epoch=self._clock(),now_monotonic=self._monotonic()),
                "pending_alert": pending.to_dict() if pending else None,
                "recent_alerts": recent,
                "telegram": self.telegram_status(),
            }
        trackers = [
            t.to_dict(self.hold_threshold_ms, self.cooldown_ms,now_epoch=self._clock(),now_monotonic=self._monotonic())
            for t in sorted(self._trackers.values(), key=lambda row: row.device_id)
        ]
        return {
            "trackers": trackers,
            "recent_alerts": [a.to_dict() for a in self._recent_alerts[:15]],
            "telegram": self.telegram_status(),
        }

    def _schedule_telegram(self, item: TeacherAlertItem) -> None:
        if self._defer_persistence:
            item.delivery_status = "QUEUED"
            self._deferred_deliveries.append(item)
            self._persist(item=item)
            return
        if len(self._background_tasks) >= 16:
            item.delivery_status, item.delivery_error = "FAILED", "DELIVERY_QUEUE_FULL"
            self._persist(item=item)
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        item.delivery_status = "QUEUED"
        task = loop.create_task(self._deliver(item))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _deliver(self, item):
        for attempt in range(3):
            item.delivery_status = "SENDING"
            item.delivery_attempts += 1
            if not await self._persist_async(item):
                item.delivery_status, item.delivery_error = 'UNKNOWN', 'ALERT_STORAGE_UNAVAILABLE'
                return  # Do not send if the delivery intent could not be saved.
            sent = await self._send_telegram_if_configured(item)
            if sent:
                item.delivery_status, item.delivery_error = "SENT", None
                break
            if item.delivery_status == "UNKNOWN":
                break  # Timeout sau gửi: Telegram có thể đã nhận; không gửi lặp mù quáng.
            if not self.telegram_status()["enabled"]:
                item.delivery_status, item.delivery_error = "DISABLED", None
                break
            item.delivery_status, item.delivery_error = "FAILED", "TELEGRAM_UNAVAILABLE"
            if not await self._persist_async(item):
                return
            if attempt < 2: await asyncio.sleep(2 ** attempt)
        await self._persist_async(item)

    async def shutdown(self):
        if self._consumer:
            try: await asyncio.wait_for(self._inbox.join(), timeout=2)
            except asyncio.TimeoutError: pass
            self._consumer.cancel()
            await asyncio.gather(self._consumer, return_exceptions=True)
            self._consumer = None
            self._inbox = None
        tasks = list(self._background_tasks)
        for task in tasks: task.cancel()
        if tasks: await asyncio.gather(*tasks, return_exceptions=True)
        self._background_tasks.clear()

    async def _send_telegram_if_configured(self, item: TeacherAlertItem) -> bool:
        self._ensure_telegram_loaded()
        if not (self._telegram_enabled and self._telegram_bot_token and self._telegram_chat_id):
            return False
        prefix = "[THỬ NGHIỆM] " if item.source == "TEST" else ""
        hr_text = f"{item.hr_bpm:.0f} BPM" if item.hr_bpm is not None else "đang đo"
        gsr_text = f"ADC {item.gsr_raw}" if item.gsr_raw is not None else "đang đo"
        text = (
            f"{prefix}CẢNH BÁO ASD-EASE: CĂNG THẲNG MỨC CAO\n"
            f"• Thiết bị: {item.device_id}\n"
            f"• Mức AI: {item.probability * 100:.1f}% (duy trì {item.hold_seconds:.0f}s >= 10s)\n"
            f"• Sinh lý: Nhịp tim {hr_text} | GSR {gsr_text}\n"
            f"• Khuyến nghị: Giáo viên nhẹ nhàng quan sát và hỗ trợ học sinh kịp thời."
        )
        url = f"https://api.telegram.org/bot{self._telegram_bot_token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.post(
                    url,
                    json={"chat_id": self._telegram_chat_id, "text": text},
                )
                if resp.status_code == 200 and resp.json().get("ok") is True:
                    item.telegram_sent = True
                    return True
                logger.warning("Telegram trả mã %s khi gửi cảnh báo.", resp.status_code)
        except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError):
            item.delivery_status, item.delivery_error = "UNKNOWN", "TELEGRAM_DELIVERY_UNCONFIRMED"
        except (httpx.HTTPError, ValueError):
            logger.warning("Không gửi được cảnh báo Telegram (mạng nội bộ offline hoặc sai cấu hình).")
        return False


teacher_alert_manager = TeacherAlertManager()
