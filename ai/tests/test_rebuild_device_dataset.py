"""Kiểm bộ tái tạo bằng fixture; không cần hoặc đưa dữ liệu người thật lên CI."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)) if str(ROOT) not in sys.path else None
from scripts import rebuild_device_dataset as tool


def batch(number: int, count: int, subject: str = "TEST_A", start: int = 0,
          hr: float | None = 80.0) -> dict:
    samples = [{"timestamp_ms": start + i * 1000, "hr_bpm": hr, "gsr_raw": 1800,
                "gsr_delta": None, "ax": 0.0, "ay": 0.0, "az": 9.0,
                "gx": 0.0, "gy": 0.0, "gz": 0.0} for i in range(count)]
    return {"batch_number": number, "saved_at": "2026-12-02T00:00:00+00:00",
            "device_id": "TEST_ESP", "subject_id": subject, "session_id": "SHARED",
            "label": 0, "context": "rest", "sample_count": count,
            "window_count": len(tool.slices(count)), "duration_seconds": count,
            "window_start_ms": start, "window_end_ms": start + (count - 1) * 1000,
            "samples": samples}


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    extractor = tmp_path / tool.EXTRACTOR
    extractor.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / tool.EXTRACTOR, extractor)
    firmware = tmp_path / "ai/edge_firmware"
    (firmware / "include").mkdir(parents=True)
    (firmware / "platformio.ini").write_text("[env:test]\n", encoding="utf-8")
    (firmware / "include/model_generated.h").write_text("// fixture model\n", encoding="utf-8")
    (firmware / "include/network_config.h").write_text("PRIVATE_FIXTURE_MUST_NOT_COPY", encoding="utf-8")
    return tmp_path


def write_source(root: Path, batches: list[dict]) -> Path:
    source = root / "source.jsonl"
    source.write_bytes(b"".join(tool.packed(b) for b in batches))
    return source


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_rebuild_matches_capture_service_and_preserves_source_boundaries(workspace: Path) -> None:
    batches = [batch(7, 75), batch(21, 12, "TEST_B", 100000, None),
               batch(33, 75, "TEST_B", 200000, 110.0)]
    source = write_source(workspace, batches)
    before = source.read_bytes()
    output, created = tool.rebuild(source, workspace / "bundle", workspace)
    assert created
    manifest = tool.verify_bundle(output)
    assert source.read_bytes() == (output / "raw_captures.jsonl").read_bytes() == before
    assert jsonl(output / "captures_log.jsonl") == [{k: v for k, v in b.items() if k != "samples"} for b in batches]
    assert manifest["summary"]["window_count"] == 7
    assert manifest["summary"]["shared_sessions_across_subjects"] == 1
    assert not (output / "baseline/ai/edge_firmware/include/network_config.h").exists()

    # Đối chiếu với API ghi capture thật trên fixture riêng, không gọi saver trên nguồn người thật.
    extractor = tool.load_extractor(workspace / tool.EXTRACTOR)
    for b in batches:
        extractor.save_labeled_capture(workspace / "legacy", b["device_id"], b["session_id"],
                                       b["label"], b["samples"], b["subject_id"], b["context"])
    def rows(path: Path) -> list[dict]:
        return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))
    actual = rows(output / "device_dataset.csv")
    assert actual == rows(workspace / "legacy/device_dataset.csv")
    assert len(actual[0]) == 41
    assert float(actual[0]["hr_mean"]) == 80.0
    assert float(actual[3]["hr_mean"]) == 75.0  # Công thức cũ có fallback, được gắn cờ.
    assert float(actual[3]["hr_valid_ratio"]) == 0.0
    assert float(actual[3]["acc_norm_mean"]) == 9.0
    assert float(actual[4]["hr_mean"]) == 110.0
    windows = jsonl(output / "window_manifest.jsonl")
    assert windows[2]["sample_slice"] == [15, 75]
    assert windows[2]["extra_tail_overlap"]
    assert windows[3]["short_window"] and windows[3]["missing_counts"]["hr_bpm"] == 12
    assert windows[0]["subject_session_group"] != windows[3]["subject_session_group"]
    assert windows[3]["preprocessing_group"] != windows[4]["preprocessing_group"]
    assert len({w["window_id"] for w in windows}) == 7


def test_gaps_missing_and_short_batches_are_retained(workspace: Path) -> None:
    b = batch(1, 60)
    for s in b["samples"][30:]:
        s["timestamp_ms"] += 20000
    b.update(window_end_ms=79000, duration_seconds=80)
    b["samples"][12]["hr_bpm"] = None
    b["samples"][12]["ax"] = None
    source = write_source(workspace, [b, batch(2, 1, start=100000)])
    output, _ = tool.rebuild(source, workspace / "bundle", workspace)
    windows = jsonl(output / "window_manifest.jsonl")
    assert windows[0]["span_ms"] == 79000
    assert windows[0]["full_window_over_65s"]
    assert windows[0]["gaps_over_2500ms"] == 1
    assert windows[0]["largest_gap_ms"] == 21000
    assert windows[0]["missing_counts"]["ax"] == 1
    assert windows[1]["observed_snapshot_rate_hz"] is None
    assert tool.verify_bundle(output)["summary"]["sample_count"] == 61


def test_rebuild_is_idempotent_and_never_overwrites(workspace: Path) -> None:
    source = write_source(workspace, [batch(1, 60)])
    output, _ = tool.rebuild(source, workspace / "bundle", workspace)
    before = {p.relative_to(output): (p.read_bytes(), p.stat().st_mtime_ns)
              for p in output.rglob("*") if p.is_file()}
    assert tool.rebuild(source, output, workspace) == (output, False)
    assert {p.relative_to(output): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in output.rglob("*") if p.is_file()} == before
    write_source(workspace, [batch(1, 60, hr=90.0)])
    with pytest.raises(ValueError, match="bộ khác"):
        tool.rebuild(source, output, workspace)
    assert (output / "raw_captures.jsonl").read_bytes() == before[Path("raw_captures.jsonl")][0]


@pytest.mark.parametrize("defect", ["nan", "bool", "missing_subject", "count", "order", "label", "duplicate"])
def test_bad_input_does_not_publish_or_change_source(workspace: Path, defect: str) -> None:
    b = batch(1, 60)
    if defect == "nan":
        b["samples"][0]["hr_bpm"] = float("nan")
    elif defect == "bool":
        b["samples"][0]["ax"] = True
    elif defect == "missing_subject":
        b.pop("subject_id")
    elif defect == "count":
        b["sample_count"] = 59
    elif defect == "order":
        b["samples"][1]["timestamp_ms"] = 0
    elif defect == "label":
        b["label"] = 1
    source = workspace / "source.jsonl"
    data = (json.dumps(b) + "\n").encode()
    if defect == "duplicate":
        data += data
    source.write_bytes(data)
    with pytest.raises(ValueError):
        tool.rebuild(source, workspace / "bundle", workspace)
    assert not (workspace / "bundle").exists()
    assert source.read_bytes() == data
    assert not list(workspace.glob(".rebuild-*"))


def test_duplicate_keys_and_overlapping_sessions_rejected(workspace: Path) -> None:
    with pytest.raises(ValueError, match="Khóa JSON lặp"):
        tool.read_batches(b'{"label":0,"label":1}\n')
    # Không trùng timestamp nhưng khoảng thời gian xen nhau trong cùng phiên.
    source = write_source(workspace, [batch(1, 60), batch(2, 60, "TEST_B", 500)])
    with pytest.raises(ValueError, match="chồng thời gian"):
        tool.rebuild(source, workspace / "bundle", workspace)


@pytest.mark.parametrize("filename", ["device_dataset.csv", "window_manifest.jsonl", "captures_log.jsonl"])
def test_verify_recomputes_content_even_if_hash_is_updated(workspace: Path, filename: str) -> None:
    source = write_source(workspace, [batch(1, 60)])
    output, _ = tool.rebuild(source, workspace / "bundle", workspace)
    path = output / filename
    original = path.read_bytes()
    if filename.endswith("csv"):
        changed = original.replace(b"80.0", b"81.0")
    elif filename.startswith("window"):
        changed = original.replace(b'"span_ms": 59000', b'"span_ms": 58000')
    else:
        changed = original.replace(b'"subject_id": "TEST_A"', b'"subject_id": "TEST_X"')
    assert changed != original
    path.write_bytes(changed)
    manifest_path = output / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][filename] = {"sha256": tool.sha(changed), "bytes": len(changed)}
    manifest_path.write_bytes(tool.packed(manifest))
    with pytest.raises(ValueError, match="Nội dung không khớp"):
        tool.verify_bundle(output)
    with pytest.raises(ValueError):
        tool.rebuild(source, output, workspace)
    assert path.read_bytes() == changed


def test_frozen_bundle_survives_current_source_or_model_changes(workspace: Path) -> None:
    source = write_source(workspace, [batch(1, 60)])
    output, _ = tool.rebuild(source, workspace / "bundle", workspace)
    source.unlink()
    (workspace / tool.EXTRACTOR).write_text("raise RuntimeError('changed')", encoding="utf-8")
    (workspace / "ai/edge_firmware/include/model_generated.h").write_text("changed", encoding="utf-8")
    assert tool.verify_bundle(output)["summary"]["window_count"] == 1
