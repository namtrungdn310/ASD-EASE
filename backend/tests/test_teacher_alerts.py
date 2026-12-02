"""Kiểm thử máy trạng thái 3 mức & cảnh báo điện thoại giáo viên (10 giây mức CAO)."""
import asyncio

import pytest

from app.schemas.telemetry import Telemetry
from app.services.teacher_alert_service import (
    TeacherAlertManager,
    evaluate_stress_tier,
)


def make_telemetry(
    timestamp_ms: int,
    probability: float | None,
    state: str = "ATTENTION",
    hr_bpm: float | None = 98.0,
    gsr_raw: int | None = 2250,
    movement_score: float | None = 0.42,
    device_id: str = "ESP32-001",
) -> Telemetry:
    return Telemetry(
        schema_version="1.0",
        device_id=device_id,
        session_id="sess-demo-01",
        timestamp_ms=timestamp_ms,
        data_origin="DEVICE",
        hr_bpm=hr_bpm,
        gsr={"raw": gsr_raw, "delta": 0.12},
        movement={"score": movement_score},
        signal_quality={"ppg": 0.92, "gsr": 0.95, "imu": 0.98},
        prediction={"probability": probability, "state": state},
        firmware_version="0.2.0",
        model_version="wesad_lr_v1_folded",
    )


def test_three_tier_hysteresis_transitions():
    tier = "NONE"
    # Dưới 80% giữ NONE
    tier = evaluate_stress_tier(tier, "NORMAL", 0.79)
    assert tier == "NONE"

    # >= 80% lên MODERATE (Căng thẳng vừa)
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.80)
    assert tier == "MODERATE"

    # Vùng đệm trễ 66%..89% giữ MODERATE
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.72)
    assert tier == "MODERATE"
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.651)
    assert tier == "MODERATE"

    # <= 65% về lại NONE (Bình thường)
    tier = evaluate_stress_tier(tier, "NORMAL", 0.65)
    assert tier == "NONE"

    # >= 90% lên thẳng HIGH (Căng thẳng cao)
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.91)
    assert tier == "HIGH"

    # > 85% giữ HIGH
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.86)
    assert tier == "HIGH"

    # 65.1%..85% hạ từ HIGH xuống MODERATE (gồm cả 85% và 74%)
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.85)
    assert tier == "MODERATE"
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.93)
    assert tier == "HIGH"
    tier = evaluate_stress_tier(tier, "ATTENTION", 0.74)
    assert tier == "MODERATE"

    # <= 65% hạ thẳng từ HIGH về NONE
    tier = evaluate_stress_tier("HIGH", "NORMAL", 0.58)
    assert tier == "NONE"


def test_moderate_stress_never_alerts_phone_even_when_long(tmp_path):
    manager = TeacherAlertManager(config_path=tmp_path / "tg.json")

    async def scenario():
        for sec in range(0, 45):
            alert = await manager.observe_telemetry(
                make_telemetry(10_000 + sec * 1000, 0.84, "ATTENTION")
            )
            assert alert is None
        snap = manager.status_snapshot("ESP32-001")
        assert snap["tracker"]["stress_tier"] == "MODERATE"
        assert snap["tracker"]["active_alert"] is None
        assert snap["recent_alerts"] == []

    asyncio.run(scenario())


def test_high_stress_10s_triggers_teacher_alert_and_supports_ack(tmp_path):
    manager = TeacherAlertManager(config_path=tmp_path / "tg.json")

    async def scenario():
        # Bắt đầu lên HIGH (92%) ở t = 10_000ms
        a0 = await manager.observe_telemetry(make_telemetry(10_000, 0.92, "ATTENTION"))
        assert a0 is None

        # Giữ 9 giây (t = 19_000ms) -> chưa báo điện thoại
        for second in range(11, 20):
            a9 = await manager.observe_telemetry(make_telemetry(second * 1000, 0.88, "ATTENTION"))
        assert a9 is None
        assert manager.status_snapshot("ESP32-001")["tracker"]["high_hold_seconds"] == 9.0

        # Đủ 10 giây liên tục (t = 20_000ms, xác suất vẫn > 85%) -> BÁO ĐIỆN THOẠI GIÁO VIÊN!
        a10 = await manager.observe_telemetry(make_telemetry(20_000, 0.91, "ATTENTION"))
        assert a10 is not None
        assert a10.source == "LIVE_AI"
        assert a10.hold_seconds == 10.0
        assert not a10.acknowledged

        # Các giây tiếp theo trong cùng đợt không spam cảnh báo lặp
        a11 = await manager.observe_telemetry(make_telemetry(21_000, 0.94, "ATTENTION"))
        assert a11 is None

        # Giáo viên bấm xác nhận trên điện thoại
        acked = manager.acknowledge_alert(a10.alert_id, acknowledged_by="Cô Lan", note="Đã hỗ trợ")
        assert acked is not None
        assert acked.acknowledged is True
        assert acked.acknowledged_by == "Cô Lan"

        # Khi học sinh hạ xuống mức VỪA (82%) sau khi đã xác nhận -> active_alert tự dọn gọn
        await manager.observe_telemetry(make_telemetry(30_000, 0.82, "ATTENTION"))
        snap = manager.status_snapshot("ESP32-001")
        assert snap["tracker"]["stress_tier"] == "MODERATE"
        assert snap["tracker"]["active_alert"] is None
        assert len(snap["recent_alerts"]) == 1
        assert snap["recent_alerts"][0]["acknowledged"] is True

    asyncio.run(scenario())


def test_drop_to_moderate_at_10s_window_cancels_pending_phone_alert(tmp_path):
    manager = TeacherAlertManager(config_path=tmp_path / "tg.json")

    async def scenario():
        await manager.observe_telemetry(make_telemetry(10_000, 0.93, "ATTENTION"))
        await manager.observe_telemetry(make_telemetry(19_000, 0.91, "ATTENTION"))
        # Đúng cửa sổ cập nhật 10s (t = 20_000ms), AI hạ xuống 84% (<= 85% -> MODERATE)
        dropped = await manager.observe_telemetry(make_telemetry(20_000, 0.84, "ATTENTION"))
        assert dropped is None
        snap = manager.status_snapshot("ESP32-001")
        assert snap["tracker"]["stress_tier"] == "MODERATE"
        assert snap["tracker"]["high_hold_ms"] == 0
        assert snap["tracker"]["active_alert"] is None

    asyncio.run(scenario())
