"""Synthetic-only tests for timestamps, causality, missingness and provenance."""
import copy
import csv
import io
import json
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.feature_extraction import shared_projection as p
from scripts import prepare_shared_features as tool


def rows(n=60):
    return p.relative_gsr(p.combine_channels({c: p.bin_channel(np.arange(n) * 1000,
        np.full(n, value)) for c, value in (("gsr", 1800), ("hr", 90), ("ax", 0), ("ay", 0), ("az", 9.81))}))


def test_complete_second_is_causal_and_end_available_hr_is_distinct():
    bins = p.bin_channel([0, 250, 999, 1000, 1999], [1, 5, 9, 50, 100])
    assert bins[1000] == (5, 3, 3)
    assert bins[2000] == (75, 2, 2)
    hr = p.bin_channel([1000, 2000], [75, 80], available_at_end=True)
    assert hr[1000] == (75, 1, 1)
    assert p.bin_channel([], []) == {}
    with pytest.raises(ValueError, match="strictly increasing"):
        p.bin_channel([1, 1], [3, 4])


def test_never_upsamples_or_fills_missing_hr():
    timeline = p.relative_gsr(p.combine_channels({"gsr": p.bin_channel([0, 4000], [100, 101])}))
    assert len(timeline) == 5
    assert [r["gsr_source_count"] for r in timeline] == [1, 0, 0, 0, 1]
    result = p.extract(timeline, 0, 5000)
    assert result["hr_mean"] is None
    assert result["hr_observed_bins"] == result["hr_observed_ratio"] == 0
    assert result["acc_norm_mean"] is None


def test_contract_order_units_and_constant_signal():
    contract = json.loads(tool.CONTRACT.read_bytes())
    result = p.extract(rows(), 0, 60000)
    assert list(result) == contract["feature_names"] == list(p.FEATURES)
    assert len(result) == 32
    assert result["acc_norm_mean"] == pytest.approx(9.81)
    assert result["acc_norm_energy"] == pytest.approx(9.81 ** 2)
    assert result["hr_mean"] == 90
    assert result["hr_observed_ratio"] == 1
    assert result["gsr_change_observed_ratio"] == pytest.approx(56 / 60)
    assert result["gsr_change_mean"] == 0


def test_causal_baseline_future_or_labels_cannot_rewrite_prefix():
    original = rows(12)
    altered = copy.deepcopy(original)
    for r in altered[7:]: r["gsr"] = 3500
    p.relative_gsr(altered)
    assert [r["gsr_change"] for r in altered[:7]] == [r["gsr_change"] for r in original[:7]]
    assert altered[-1]["gsr_change"] == pytest.approx(abs(np.log(3500 / 1800)))
    for r in altered: r["label"] = 1
    p.relative_gsr(altered)
    assert altered[-1]["gsr_change"] == pytest.approx(abs(np.log(3500 / 1800)))


def test_baseline_carries_across_batches_but_resets_after_long_gap():
    state = {}
    a, b = rows(5), rows(2)
    p.relative_gsr(a, state)
    for r in b: r["end_ms"] += 5000; r["gsr"] = 2000
    p.relative_gsr(b, state)
    assert b[0]["gsr_change"] == pytest.approx(abs(np.log(2000 / 1800)))
    for r in b: r["end_ms"] += 32000
    p.relative_gsr(b, state)
    assert b[-1]["gsr_change"] is None


def test_missing_axis_not_zero_and_gap_not_connected():
    r = rows(8)
    r[5]["hr"] = None
    r[6]["hr"] = 180
    r[7]["hr"] = None
    for item in r: item["ay"] = None
    f = p.extract(r, 0, 8000)
    assert f["acc_norm_mean"] is None
    assert f["hr_diff_mean"] == 0  # 90 to 180 is separated by a missing bin.
    assert f["hr_observed_ratio"] == .75


def test_timestamp_windows_keep_tail_and_short_without_stretching():
    assert p.spans(0, 59000) == [(0, 59000)]
    assert p.spans(0, 91803) == [(0, 60000), (10000, 70000), (20000, 80000),
                                  (30000, 90000), (31803, 91803)]
    # Actual source bins are integer seconds, so preparation always uses aligned intervals.
    assert p.spans(1000, 92000)[-1] == (32000, 92000)


def test_adc_rails_retained_as_counts_not_valid_measurements():
    channel = p.bin_channel([0, 1000, 2000], [0, 4095, 2000], minimum=0, maximum=4095)
    assert channel[1000] == channel[2000] == (None, 1, 0)
    assert channel[3000] == (2000, 1, 1)


def test_segment_provenance_preserves_short_stress_and_source_counts():
    b = tool.Builder()
    r = rows(59)
    b.add_segment(source="DEVICE", cohort="field", subject="TEST_11", recording="S", segment="48",
        label=1, rows=r, source_kind="adc", label_method="test")
    assert len(b.features) == 1
    assert b.features[0]["label"] == 1
    assert b.windows[0]["short_window"]
    assert b.windows[0]["source_observation_counts"]["gsr"] == 59
    assert b.windows[0]["expected_bins"] == 59
    assert "label" not in p.FEATURES and "subject_id" not in p.FEATURES


@pytest.fixture
def wesad_fixture(tmp_path):
    folder = tmp_path / "normalized/signals/S99"
    folder.mkdir(parents=True)
    hashes = {}
    for name, value, hz in (("eda_us", 2., 4), ("acc_x_ms2", 0., 32),
                            ("acc_y_ms2", 0., 32), ("acc_z_ms2", 9.81, 32)):
        data = "time_ms,value\n" + "".join(f"{i*1000/hz},{value}\n" for i in range(25 * hz))
        (folder / (name + ".csv")).write_bytes(data.encode())
        hashes[name + ".csv"] = tool.sha(data.encode())
    labels = "source_label_code,start_ms,end_ms\n1,0,25000\n"
    (folder / "labels.csv").write_bytes(labels.encode())
    hashes["labels.csv"] = tool.sha(labels.encode())
    (folder / "metadata.json").write_text(json.dumps({"normalization_version": "wesad-normalization-v1", "output_sha256": hashes}))
    review = tmp_path / "hr/S99"
    review.mkdir(parents=True)
    (review.parent / "report.json").write_text("{}")
    data = "time_ms,msptd_gated_bpm,ecg_hr_bpm,target_label\n" + "".join(f"{i*1000},90,999,1\n" for i in range(1, 26))
    path = review / "comparison_published.csv"
    path.write_text(data, encoding="utf-8")
    return tmp_path / "normalized", review.parent, path, data, folder


def test_wesad_loader_excludes_ecg_and_prior_label_hr(wesad_fixture):
    normalized, review, path, data, folder = wesad_fixture
    a = tool.Builder()
    a.add_wesad(normalized, review)
    assert a.features[0]["hr_mean"] == 90
    assert a.features[0]["hr_observed_bins"] == 16
    assert a.features[0]["label"] == 0  # Labels come only from protocol intervals.
    path.write_text(data.replace(",999,1", ",12,0"), encoding="utf-8")
    b = tool.Builder()
    b.add_wesad(normalized, review)
    assert a.features == b.features
    with (folder / "eda_us.csv").open("a") as stream: stream.write("25000,100\n")
    with pytest.raises(ValueError, match="checksum"):
        tool.Builder().add_wesad(normalized, review)


def test_full_bundle_reproducible_and_refuses_source_change(tmp_path, wesad_fixture):
    from scripts import apply_dataset_annotations as annotation
    samples = [{"timestamp_ms": i * 1000, "hr_bpm": None, "gsr_raw": 1800,
        "gsr_delta": None, "ax": 0, "ay": 0, "az": 9.81, "gx": 0, "gy": 0, "gz": 0} for i in range(6)]
    batch = dict(batch_number=1, saved_at="2026-12-02", device_id="FIXTURE",
        subject_id="FIELD_TEST", session_id="FIXTURE_SESSION", label=0, context="rest",
        sample_count=6, window_count=1, duration_seconds=6, window_start_ms=0,
        window_end_ms=5000, samples=samples)
    source = tmp_path / "source.jsonl"
    source.write_bytes(annotation.packed(batch))
    notes = tmp_path / "notes.json"
    notes.write_bytes(annotation.packed({"format": annotation.FORMAT, "mapping_status": "confirmed",
        "source_sha256": tool.sha(source.read_bytes()), "participants": {"FIELD_TEST": {"cohort": "field"}},
        "label_changes": []}))
    bundle = tmp_path / "device"
    annotation.write_bundle(source, notes, bundle)
    normalized, review, path, data, _ = wesad_fixture
    output = tmp_path / "candidate"
    a = tool.build(bundle, normalized, review, output)
    assert a["window_count"] == 2 and not a["deployment_ready"]
    assert not a["train_validation_test_created"]
    b = tool.build(bundle, normalized, review, output)
    assert a == b
    records = list(csv.DictReader(io.StringIO((output / "dataset.csv").read_text())))
    device = next(r for r in records if r["source"] == "DEVICE")
    assert device["hr_mean"] == "" and device["hr_observed_bins"] == "0"
    path.write_text(data.replace(",90,", ",100,"), encoding="utf-8")
    with pytest.raises(ValueError, match="Source changed"):
        tool.build(bundle, normalized, review, output)


def test_output_tampering_detected(tmp_path):
    (tmp_path / "dataset.csv").write_bytes(b"fixture")
    (tmp_path / "manifest.json").write_bytes(tool.packed({"outputs_sha256": {"dataset.csv": tool.sha(b"fixture")}}))
    tool.verify(tmp_path)
    (tmp_path / "dataset.csv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"): tool.verify(tmp_path)
