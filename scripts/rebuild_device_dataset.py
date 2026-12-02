"""Tái tạo bộ capture riêng, giữ nguồn và đóng băng công thức/model để đối chiếu.

Không huấn luyện, sửa canonical, kết nối thiết bị hoặc gửi cảnh báo.
CSV dùng công thức capture hiện tại, chưa phải bộ đặc trưng đã xác nhận parity ESP.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXTRACTOR = Path("backend/app/services/dataset_capture_service.py")
RECIPE = "capture-60-samples-step-10-per-batch-v1"
SAMPLE_FIELDS = ("hr_bpm", "gsr_raw", "gsr_delta", "ax", "ay", "az", "gx", "gy", "gz")
PAYLOADS = ("raw_captures.jsonl", "captures_log.jsonl", "device_dataset.csv", "window_manifest.jsonl")
LIMITATIONS = [
    "CSV được tái tạo bằng code đóng băng hiện tại; không phải CSV lịch sử đã xác minh từng byte.",
    "CSV giữ phép điền thiếu cũ: HR trống toàn cửa sổ thành 75 với hr_is_valid=0; đây không phải nhịp đo.",
    "Cửa sổ theo số mẫu, không resample thời gian; đoạn ngắn/thiếu/gap được giữ và gắn cờ.",
    "ADC→EDA là phép ánh xạ hiện có, chưa chứng minh tương đương phép đo µS đã hiệu chuẩn.",
    "Không đủ RED/IR, RR, chất lượng và phiên bản lúc thu để tái hiện toàn bộ firmware.",
    "Bản nguồn/model đối chứng không chứng minh binary đang nạp trên ESP hoặc độ chính xác thực địa.",
    "Chưa chia train/test, chưa train; cửa sổ chồng lấn không phải ví dụ độc lập.",
]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def packed(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def strict_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Khóa JSON lặp: {key}")
        result[key] = value
    return result


def reject_constant(value: str) -> None:
    raise ValueError(f"Số JSON không hợp lệ: {value}")


def decode_json(data: str | bytes) -> Any:
    return json.loads(data, object_pairs_hook=strict_pairs, parse_constant=reject_constant)


def slices(n: int) -> list[tuple[int, int]]:
    if n < 60:
        return [(0, n)]
    result = [(i, i + 60) for i in range(0, n - 59, 10)]
    if (n - 60) % 10:
        result.append((n - 60, n))
    return result


def integer(value: Any) -> bool:
    return type(value) is int and 0 <= value <= 2**53 - 1


def read_batches(data: bytes) -> list[tuple[int, dict[str, Any]]]:
    batches = []
    batch_ids: set[int] = set()
    sample_ids: set[tuple[Any, ...]] = set()
    intervals: dict[tuple[Any, ...], list[tuple[int, int]]] = defaultdict(list)
    for line_no, line in enumerate(data.decode("utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        b = decode_json(line)
        if not isinstance(b, dict):
            raise ValueError(f"Dòng {line_no}: cần JSON object")
        for name in ("subject_id", "device_id", "saved_at", "context"):
            if not isinstance(b.get(name), str) or not b[name].strip():
                raise ValueError(f"Dòng {line_no}: thiếu {name}")
        if "session_id" not in b or (b["session_id"] is not None and not isinstance(b["session_id"], str)):
            raise ValueError(f"Dòng {line_no}: session_id không hợp lệ")
        if type(b.get("label")) is not int or b["label"] not in (0, 1):
            raise ValueError(f"Dòng {line_no}: nhãn phải là 0/1")
        known_context = {"rest": 0, "active": 0, "stress_mild": 1, "stress_high": 1}
        if b["context"] in known_context and b["label"] != known_context[b["context"]]:
            raise ValueError(f"Dòng {line_no}: nhãn/ngữ cảnh mâu thuẫn")
        batch_id = b.get("batch_number")
        if not integer(batch_id) or batch_id in batch_ids:
            raise ValueError(f"Dòng {line_no}: batch_number sai hoặc lặp")
        batch_ids.add(batch_id)
        samples = b.get("samples")
        if not isinstance(samples, list) or not samples:
            raise ValueError(f"Dòng {line_no}: samples rỗng hoặc sai kiểu")
        previous = -1
        for s in samples:
            if not isinstance(s, dict) or not integer(s.get("timestamp_ms")) or s["timestamp_ms"] <= previous:
                raise ValueError(f"Dòng {line_no}: timestamp phải nguyên, tăng và an toàn JSON")
            previous = s["timestamp_ms"]
            key = (b["device_id"], b["session_id"], previous)
            if key in sample_ids:
                raise ValueError(f"Dòng {line_no}: snapshot trùng thiết bị/phiên/thời gian")
            sample_ids.add(key)
            for name in SAMPLE_FIELDS:
                if name not in s:
                    raise ValueError(f"Dòng {line_no}: thiếu trường mẫu {name}; dùng null nếu không có")
                value = s[name]
                if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                    raise ValueError(f"Dòng {line_no}: {name} không phải số hữu hạn/null")
            if s["hr_bpm"] is not None and not 20 <= s["hr_bpm"] <= 240:
                raise ValueError(f"Dòng {line_no}: HR ngoài schema API")
            if s["gsr_raw"] is not None and (not integer(s["gsr_raw"]) or s["gsr_raw"] > 4095):
                raise ValueError(f"Dòng {line_no}: ADC ngoài schema API")
        start, end = samples[0]["timestamp_ms"], samples[-1]["timestamp_ms"]
        expected = {"sample_count": len(samples), "window_count": len(slices(len(samples))),
                    "window_start_ms": start, "window_end_ms": end,
                    "duration_seconds": max(1, int(round((end - start) / 1000)) + 1)}
        for name, value in expected.items():
            if type(b.get(name)) is not int or b[name] != value:
                raise ValueError(f"Dòng {line_no}: metadata {name} không khớp")
        intervals[(b["device_id"], b["session_id"])].append((start, end))
        batches.append((line_no, b))
    if not batches:
        raise ValueError("Không có lượt thu trong nguồn")
    for ranges in intervals.values():
        ordered = sorted(ranges)
        if any(b[0] <= a[1] for a, b in zip(ordered, ordered[1:])):
            raise ValueError("Các đợt chồng thời gian trong cùng thiết bị/phiên")
    return batches


def load_extractor(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location("capture_reference", path)
    if spec is None or spec.loader is None:
        raise ValueError("Không tải được bộ trích xuất")
    module = importlib.util.module_from_spec(spec)
    # Không sinh __pycache__ bên trong bản đối chứng.
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


def group_id(parts: list[Any]) -> str:
    return sha(packed(parts))


def derive(data: bytes, extractor: Any) -> tuple[dict[str, bytes], dict[str, Any]]:
    batches = read_batches(data)
    source_hash = sha(data)
    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=extractor.DATASET_COLUMNS, lineterminator="\n")
    writer.writeheader()
    logs, windows = [], []
    subjects: dict[str, set[int]] = defaultdict(set)
    session_subjects: dict[tuple[Any, ...], set[str]] = defaultdict(set)
    batch_labels: Counter[str] = Counter()
    sample_labels: Counter[str] = Counter()
    window_labels: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    raw_gaps: list[int] = []
    for line_no, b in batches:
        logs.append(packed({k: v for k, v in b.items() if k != "samples"}))
        samples = b["samples"]
        subjects[b["subject_id"]].add(b["label"])
        session_subjects[(b["device_id"], b["session_id"])].add(b["subject_id"])
        batch_labels[str(b["label"])] += 1
        sample_labels[str(b["label"])] += len(samples)
        raw_gaps.extend(t["timestamp_ms"] - s["timestamp_ms"] for s, t in zip(samples, samples[1:]))
        missing.update(name for s in samples for name in SAMPLE_FIELDS if s[name] is None)
        # Đúng công thức save_labeled_capture: nền EDA bắt đầu lại ở mỗi batch.
        eda = extractor._adc_series_to_eda_us(extractor._extract_raw_adc_series(samples))
        for lo, hi in slices(len(samples)):
            win = samples[lo:hi]
            features = extractor.extract_window_features(win, precomputed_eda=eda[lo:hi])
            if any(type(v) not in (int, float) or not math.isfinite(v) for v in features.values()):
                raise ValueError("Bộ trích xuất trả đặc trưng không hữu hạn")
            row = {"subject_id": b["subject_id"], "window_start_ms": win[0]["timestamp_ms"],
                   "window_end_ms": win[-1]["timestamp_ms"], "source_label_code": 2 if b["label"] else 1,
                   "label": b["label"], **features}
            writer.writerow(row)
            gaps = [t["timestamp_ms"] - s["timestamp_ms"] for s, t in zip(win, win[1:])]
            span = row["window_end_ms"] - row["window_start_ms"]
            window = {
                "window_id": group_id([source_hash, line_no, lo, hi]),
                "csv_data_row": len(windows) + 1, "source_line": line_no,
                "batch_number": b["batch_number"], "subject_id": b["subject_id"],
                "device_id": b["device_id"], "session_id": b["session_id"],
                "label": b["label"], "context": b["context"],
                "subject_group": group_id([b["subject_id"]]),
                "subject_session_group": group_id([b["subject_id"], b["device_id"], b["session_id"]]),
                "preprocessing_group": group_id([b["subject_id"], b["device_id"], b["session_id"], b["batch_number"]]),
                "sample_slice": [lo, hi], "sample_count": hi - lo,
                "start_ms": row["window_start_ms"], "end_ms": row["window_end_ms"], "span_ms": span,
                "observed_snapshot_rate_hz": ((hi - lo - 1) * 1000 / span) if span else None,
                "short_window": hi - lo < 60,
                "extra_tail_overlap": len(samples) >= 60 and hi == len(samples) and lo % 10 != 0,
                "full_window_over_65s": hi - lo == 60 and span > 65000,
                "gaps_over_2500ms": sum(g > 2500 for g in gaps),
                "largest_gap_ms": max(gaps, default=0),
                "missing_counts": {k: sum(s[k] is None for s in win) for k in SAMPLE_FIELDS},
                "hr_valid_ratio": features["hr_valid_ratio"],
            }
            windows.append(window)
            window_labels[str(b["label"])] += 1
    summary = {
        "batch_count": len(batches), "subject_count": len(subjects),
        "session_count": len(session_subjects), "sample_count": sum(sample_labels.values()),
        "window_count": len(windows), "batch_labels": dict(batch_labels),
        "sample_labels": dict(sample_labels), "window_labels": dict(window_labels),
        "subjects_with_both_labels": sum(len(v) == 2 for v in subjects.values()),
        "subjects_with_only_nonstress": sum(v == {0} for v in subjects.values()),
        "shared_sessions_across_subjects": sum(len(v) > 1 for v in session_subjects.values()),
        "short_windows": sum(w["short_window"] for w in windows),
        "extra_tail_overlap_windows": sum(w["extra_tail_overlap"] for w in windows),
        "full_windows_over_65s": sum(w["full_window_over_65s"] for w in windows),
        "gaps_over_2500ms": sum(g > 2500 for g in raw_gaps),
        "largest_gap_ms": max(raw_gaps, default=0),
        "missing_counts": {k: missing[k] for k in SAMPLE_FIELDS},
    }
    return {"raw_captures.jsonl": data, "captures_log.jsonl": b"".join(logs),
            "device_dataset.csv": csv_buffer.getvalue().encode("utf-8"),
            "window_manifest.jsonl": b"".join(packed(w) for w in windows)}, summary


def baseline_paths(root: Path) -> list[Path]:
    paths = [root / EXTRACTOR, root / "ai/edge_firmware/platformio.ini"]
    for directory in ("include", "src"):
        paths.extend(p for p in (root / "ai/edge_firmware" / directory).rglob("*")
                     if p.is_file() and p.suffix in (".h", ".hpp", ".cpp") and p.name != "network_config.h")
    paths.extend(p for directory in ("ai/models/production", "ai/models/device/real-p01-v1")
                 for p in (root / directory).glob("*.json"))
    return sorted(set(paths))


def git_provenance(root: Path) -> dict[str, Any]:
    def run(*args: str) -> str | None:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8")
        return result.stdout.strip() if result.returncode == 0 else None
    try:
        return {"head": run("rev-parse", "HEAD"), "branch": run("branch", "--show-current"),
                "working_tree_status": run("status", "--short"), "hardware_binary_verified": False}
    except FileNotFoundError:
        return {"head": None, "hardware_binary_verified": False}


def safe_relative(name: str) -> Path:
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("Đường dẫn manifest không an toàn")
    return path


def verify_bundle(output: Path) -> dict[str, Any]:
    output = output.resolve()
    manifest = decode_json((output / "dataset_manifest.json").read_bytes())
    if manifest["format_version"] != 1 or manifest["recipe"]["name"] != RECIPE:
        raise ValueError("Phiên bản công thức không được hỗ trợ")
    recorded = manifest["files"]
    if not set(PAYLOADS).issubset(recorded) or f"baseline/{EXTRACTOR.as_posix()}" not in recorded:
        raise ValueError("Manifest thiếu file bắt buộc")
    for name, expected in recorded.items():
        path = output / safe_relative(name)
        if not path.resolve().is_relative_to(output):
            raise ValueError("File manifest nằm ngoài bundle")
        data = path.read_bytes()
        if {"sha256": sha(data), "bytes": len(data)} != expected:
            raise ValueError(f"Hash/kích thước không khớp: {name}")
    raw = (output / "raw_captures.jsonl").read_bytes()
    if sha(raw) != manifest["recipe"]["source_sha256"]:
        raise ValueError("Nguồn raw không khớp recipe")
    if sha(packed(manifest["recipe"])) != manifest["recipe_sha256"]:
        raise ValueError("Fingerprint recipe không khớp")
    for relative, expected in manifest["recipe"]["baseline_hashes"].items():
        if recorded.get(f"baseline/{relative}", {}).get("sha256") != expected:
            raise ValueError("Baseline không khớp recipe")
    if recorded.get("baseline/rebuild_device_dataset.py", {}).get("sha256") != manifest["recipe"]["builder_sha256"]:
        raise ValueError("Builder đóng băng không khớp recipe")
    expected_payloads, summary = derive(raw, load_extractor(output / "baseline" / EXTRACTOR))
    # Đối chiếu cả nội dung tái tính, không chỉ tin hash hoặc số lượng trong manifest.
    for name, data in expected_payloads.items():
        if (output / name).read_bytes() != data:
            raise ValueError(f"Nội dung không khớp raw/công thức: {name}")
    if summary != manifest["summary"]:
        raise ValueError("Tổng hợp manifest không khớp dữ liệu")
    return manifest


def rebuild(source: Path, output: Path | None = None, root: Path = ROOT) -> tuple[Path, bool]:
    root, source = root.resolve(), source.resolve()
    raw = source.read_bytes()
    # Chụp byte một lần để recipe và baseline không lệch nếu IDE sửa giữa chừng.
    baseline = {p.relative_to(root).as_posix(): p.read_bytes() for p in baseline_paths(root)}
    builder = Path(__file__).read_bytes()
    recipe = {"name": RECIPE, "source_sha256": sha(raw), "builder_sha256": sha(builder),
              "baseline_hashes": {k: sha(v) for k, v in baseline.items()}}
    fingerprint = sha(packed(recipe))
    output = (output or root / "ai/data/collected/imports" / sha(raw)[:12] / f"rebuilt-{fingerprint[:12]}").resolve()
    if output.exists():
        manifest = verify_bundle(output)
        if manifest["recipe"] != recipe:
            raise ValueError("Thư mục đã có bộ khác; chọn thư mục mới, không ghi đè")
        return output, False
    if source.is_relative_to(output):
        raise ValueError("Không đặt đầu ra bao quanh file nguồn")
    read_batches(raw)
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".rebuild-", dir=output.parent)).resolve()
    try:
        for name, data in baseline.items():
            path = stage / "baseline" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (stage / "baseline/rebuild_device_dataset.py").write_bytes(builder)
        payloads, summary = derive(raw, load_extractor(stage / "baseline" / EXTRACTOR))
        for name, data in payloads.items():
            (stage / name).write_bytes(data)
        files = {p.relative_to(stage).as_posix(): {"sha256": sha(p.read_bytes()), "bytes": p.stat().st_size}
                 for p in sorted(stage.rglob("*")) if p.is_file()}
        manifest = {"format_version": 1, "recipe": recipe, "recipe_sha256": fingerprint,
                    "source_filename": source.name, "git": git_provenance(root),
                    "summary": summary, "files": files, "limitations": LIMITATIONS}
        (stage / "dataset_manifest.json").write_bytes(packed(manifest))
        verify_bundle(stage)
        # Rename chỉ công bố bộ hoàn chỉnh; không thay thư mục đã tồn tại.
        if output.exists():
            raise ValueError("Đầu ra vừa được tạo bởi tiến trình khác; không ghi đè")
        stage.rename(output)
    finally:
        if stage.exists():
            if stage.parent != output.parent.resolve() or not stage.name.startswith(".rebuild-"):
                raise ValueError("Không xóa thư mục tạm ngoài vùng xử lý")
            shutil.rmtree(stage)
    return output, True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "raw_captures.jsonl")
    parser.add_argument("--output", type=Path, help="Thư mục mới; không append hoặc ghi đè")
    parser.add_argument("--verify", type=Path, metavar="BUNDLE", help="Chỉ kiểm bộ đã chụp, không cần nguồn/model hiện tại")
    args = parser.parse_args()
    try:
        if args.verify:
            output, created = args.verify.resolve(), False
            manifest = verify_bundle(output)
        else:
            output, created = rebuild(args.input, args.output)
            manifest = verify_bundle(output)
        s = manifest["summary"]
        print(f"{'Đã tạo' if created else 'Đã kiểm, không ghi lại'}: {output}")
        print(f"{s['subject_count']} mã người | {s['batch_count']} đợt | {s['sample_count']} snapshot | {s['window_count']} cửa sổ")
        print(f"Recipe SHA-256: {manifest['recipe_sha256']}")
        print("Chưa huấn luyện, thay model hoặc nạp firmware. Xem limitations trong manifest.")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(1, f"Không tái tạo/kiểm được: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
