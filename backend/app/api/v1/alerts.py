"""API trạng thái cảnh báo giáo viên, xác nhận hỗ trợ trên điện thoại & cấu hình Telegram."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.security import operator_auth
from app.services.teacher_alert_service import teacher_alert_manager
from app.core.teacher_security import alert_principal, require_device

router = APIRouter(tags=["teacher-alerts"])


class AcknowledgePayload(BaseModel):
    acknowledged_by: str = Field(default="Giáo viên", max_length=80)
    note: str | None = Field(default=None, max_length=200)


class SnoozePayload(BaseModel):
    device_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    minutes: int = Field(default=3, ge=1, le=15)


class TestAlertPayload(BaseModel):
    device_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class TelegramConfigPayload(BaseModel):
    bot_token: str | None = Field(default=None, max_length=256)
    chat_id: str | None = Field(default=None, max_length=128)
    enabled: bool = True


@router.get("/alerts/status")
def get_alert_status(
    device_id: str | None = Query(default=None, max_length=64),
    principal=Depends(alert_principal),
) -> dict:
    if device_id:
        require_device(principal, device_id)
    data = teacher_alert_manager.status_snapshot(device_id=device_id)
    if principal["devices"] is not None:
        allowed = set(principal["devices"])
        if "trackers" in data: data["trackers"] = [t for t in data["trackers"] if t["device_id"] in allowed]
        data["recent_alerts"] = [a for a in data["recent_alerts"] if a["device_id"] in allowed]
        data["telegram"] = {**data["telegram"], "chat_id": "", "masked_token": ""}
    data["persistence_error"] = teacher_alert_manager.persistence_error
    data["observation_drops"] = teacher_alert_manager.observation_drops
    return data


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_teacher_alert(alert_id: str, payload: AcknowledgePayload, principal=Depends(alert_principal)) -> dict:
    target = teacher_alert_manager.find_alert(alert_id)
    if target is None: raise HTTPException(404, "ALERT_NOT_FOUND")
    require_device(principal, target.device_id)
    item = teacher_alert_manager.acknowledge_alert(
        alert_id,
        acknowledged_by=payload.acknowledged_by,
        note=payload.note,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="ALERT_NOT_FOUND")
    return {"acknowledged": True, "alert": item.to_dict()}


@router.post("/alerts/snooze")
def snooze_teacher_alert(payload: SnoozePayload, principal=Depends(alert_principal)) -> dict:
    require_device(principal, payload.device_id)
    tracker = teacher_alert_manager.snooze_device(payload.device_id, minutes=payload.minutes)
    return {"snoozed": True, "tracker": tracker}


@router.post("/alerts/test", dependencies=[Depends(operator_auth)])
async def send_test_teacher_alert(payload: TestAlertPayload) -> dict:
    item = await teacher_alert_manager.trigger_test_alert(payload.device_id)
    return {
        "triggered": True,
        "alert": item.to_dict(),
        "telegram": teacher_alert_manager.telegram_status(),
    }


@router.post("/alerts/telegram", dependencies=[Depends(operator_auth)])
def update_telegram_config(payload: TelegramConfigPayload) -> dict:
    status = teacher_alert_manager.configure_telegram(
        bot_token=payload.bot_token,
        chat_id=payload.chat_id,
        enabled=payload.enabled,
    )
    return {"updated": True, "telegram": status}
