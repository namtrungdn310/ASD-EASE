import csv
import json
from pathlib import Path
from app.services.dataset_capture_service import DATASET_COLUMNS
from conftest import OP_HEADERS


def _make_samples(count: int, start_sec: int = 61, hr: float = 88.0, gsr: int = 1900):
    return [
        {
            "timestamp_ms": (start_sec + i) * 1000,
            "hr_bpm": hr + (i % 5) * 0.5,
            "gsr_raw": gsr + (i % 4) * 12,
            "gsr_delta": None,
            "ax": 0.1 * ((i % 3) - 1),
            "ay": 0.05,
            "az": 9.81,
            "gx": 0.2,
            "gy": -0.1,
            "gz": 0.05,
        }
        for i in range(count)
    ]


def test_dataset_capture_uses_fraction_motion_intensity_and_continuous_gsr_baseline(client, tmp_path):
    client.app.state.settings.collected_dataset_dir = str(tmp_path)
    samples = _make_samples(75, gsr=1600)
    # Create high vibration in second half + persistent higher GSR shift in final 15 samples
    for i in range(len(samples)):
        if i >= 30:
            samples[i]["ax"] = 4.5 if (i % 2 == 0) else 0.0
        if i >= 60:
            samples[i]["gsr_raw"] = 2100

    from app.services.dataset_capture_service import save_labeled_capture
    save_labeled_capture(tmp_path, "TEST-ESP", "TEST-SESSION", 0, samples,
                         subject_id="TEST_PERSON", context="active")

    rows = list(csv.DictReader((Path(tmp_path) / "device_dataset.csv").open("r", encoding="utf-8", newline="")))
    assert len(rows) == 3
    for row in rows:
        motion = float(row["acc_motion_intensity"])
        assert 0.0 < motion <= 1.0
    # Final window has both earlier calm GSR=1600 baseline AND elevated tail GSR=2100 -> eda_mean > neutral 1.9574
    assert float(rows[-1]["eda_mean"]) > 2.05
