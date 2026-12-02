"""Immutable grouped train/validation/test split. Does not fit or deploy anything."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai"))
sys.path.insert(0, str(ROOT))
from src.feature_extraction import grouped_split as g
from src.feature_extraction import shared_projection as p
from scripts.prepare_shared_features import verify as verify_parent

FORMAT = "shared-stress-grouped-split-v1"


def sha(data): return hashlib.sha256(data).hexdigest()
def packed(obj): return (json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def load_parent(path):
    manifest = verify_parent(path)
    if manifest["feature_version"] != p.VERSION or manifest["feature_names"] != list(p.FEATURES):
        raise ValueError("Unexpected feature version/order")
    contract = json.loads((path / "contract.json").read_bytes())
    if contract["feature_names"] != list(p.FEATURES): raise ValueError("Feature contract differs")
    records = list(csv.DictReader(io.StringIO((path / "dataset.csv").read_text(encoding="utf-8"))))
    metadata = [json.loads(line) for line in (path / "windows.jsonl").read_bytes().splitlines() if line.strip()]
    if len(records) != len(metadata) or len(records) != manifest["window_count"]:
        raise ValueError("Dataset and window manifest row count mismatch")
    for r, m in zip(records, metadata):
        for key in ("window_id", "source", "cohort", "subject_id", "recording_id", "segment_id", "label", "window_start_ms", "window_end_ms"):
            if str(r[key]) != str(m[key]): raise ValueError("CSV metadata mismatch: " + key)
        if m["feature_version"] != p.VERSION: raise ValueError("Mixed feature version")
        for name in p.FEATURES:
            if r[name] != "" and not math.isfinite(float(r[name])): raise ValueError("Nonfinite feature")
    if len({r["window_id"] for r in records}) != len(records): raise ValueError("Duplicate input window ID")
    return manifest, records, metadata


def recipe_hash():
    paths = (Path(__file__), ROOT / "ai/src/feature_extraction/grouped_split.py")
    return sha(packed({str(f.relative_to(ROOT)): sha(f.read_bytes()) for f in paths}))


def verify(output):
    m = json.loads((output / "manifest.json").read_bytes())
    if m["format"] != FORMAT: raise ValueError("Unexpected split format")
    for relative, expected in m["outputs_sha256"].items():
        if sha((output / relative).read_bytes()) != expected:
            raise ValueError("Split checksum mismatch: " + relative)
    rows, assignment = [], {}
    contract = json.loads((output / "contract.json").read_bytes())
    for split in g.PARTITIONS:
        folder = output / split
        features = list(csv.DictReader(io.StringIO((folder / "X.csv").read_text(encoding="utf-8"))))
        labels = list(csv.DictReader(io.StringIO((folder / "y.csv").read_text(encoding="utf-8"))))
        metadata = [json.loads(line) for line in (folder / "windows.jsonl").read_bytes().splitlines() if line.strip()]
        with (folder / "X.csv").open(encoding="utf-8", newline="") as stream:
            if next(csv.reader(stream)) != contract["feature_names"]: raise ValueError("Unexpected feature columns")
        if not (len(features) == len(labels) == len(metadata)): raise ValueError("Partition row alignment mismatch")
        for label, row in zip(labels, metadata):
            if set(label) != {"label"} or int(label["label"]) != row["label"]:
                raise ValueError("Partition label mismatch")
            if row["split"] != split: raise ValueError("Partition metadata mismatch")
            if row["window_id"] in assignment: raise ValueError("Repeated assigned window")
            assignment[row["window_id"]] = split
        rows.extend(metadata)
    audit = g.assert_no_leakage(rows, assignment)
    if audit != m["protocol"]["audit"]: raise ValueError("Leakage audit differs")
    return m


def partition_stats(rows, assignment):
    result = {}
    for split in g.PARTITIONS:
        selected = [r for r in rows if assignment[r["window_id"]] == split]
        label_counts = Counter(str(r["label"]) for r in selected)
        cohorts = sorted({r["cohort"] for r in selected})
        result[split] = {"windows": len(selected), "fraction": len(selected) / len(rows),
            "labels": dict(label_counts), "subjects": sorted({r["subject_group"] for r in selected}),
            "sessions": len({(r["source"], r["session_group"]) for r in selected}),
            "by_cohort_label": {c: dict(Counter(str(r["label"]) for r in selected if r["cohort"] == c)) for c in cohorts},
            "short_windows": sum(r["short_window"] for r in selected),
            "windows_with_empty_bins": sum(r["empty_bins"] > 0 for r in selected),
            "windows_with_missing_features": sum(r["missing_feature_count"] > 0 for r in selected)}
    return result


def build(parent, identity_path, output):
    parent, identity_path, output = parent.resolve(), identity_path.resolve(), output.resolve()
    parent_bytes, identity_bytes = (parent / "manifest.json").read_bytes(), identity_path.read_bytes()
    parent_sha, identity_sha = sha(parent_bytes), sha(identity_bytes)
    _, records, metadata = load_parent(parent)
    confirmation = json.loads(identity_bytes)
    g.validate_identity(metadata, confirmation, parent_sha)
    if output.exists():
        manifest = verify(output)
        if (manifest["parent_manifest_sha256"], manifest["identity_confirmation_sha256"], manifest["recipe_sha256"]) != (parent_sha, identity_sha, recipe_hash()):
            raise ValueError("Split recipe/input changed; choose a NEW output directory")
        return manifest
    if parent.is_relative_to(output) or identity_path.is_relative_to(output):
        raise ValueError("Output cannot contain an input")
    assignment, protocol = g.split_rows(metadata)
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".grouped-split-", dir=output.parent))
    for split in g.PARTITIONS:
        folder = stage / split
        folder.mkdir()
        with (folder / "X.csv").open("w", encoding="utf-8", newline="") as xs, (folder / "y.csv").open("w", encoding="utf-8", newline="") as ys, (folder / "windows.jsonl").open("wb") as ms:
            xwriter, ywriter = csv.DictWriter(xs, p.FEATURES, lineterminator="\n"), csv.writer(ys, lineterminator="\n")
            xwriter.writeheader()
            ywriter.writerow(["label"])
            for record, row in zip(records, metadata):
                if assignment[row["window_id"]] != split: continue
                xwriter.writerow({key: record[key] for key in p.FEATURES})
                ywriter.writerow([row["label"]])
                ms.write(packed({**row, "split": split}))
    (stage / "parent_manifest.json").write_bytes(parent_bytes)
    (stage / "contract.json").write_bytes((parent / "contract.json").read_bytes())
    (stage / "identity_confirmation.json").write_bytes(identity_bytes)
    (stage / "grouped_split.py").write_bytes((ROOT / "ai/src/feature_extraction/grouped_split.py").read_bytes())
    (stage / "split_shared_features.py").write_bytes(Path(__file__).read_bytes())
    manifest = {"format": FORMAT, "status": "SPLIT_ONLY_NOT_TRAINED", "feature_version": p.VERSION,
        "feature_names": list(p.FEATURES), "parent_manifest_sha256": parent_sha,
        "identity_confirmation_sha256": identity_sha, "recipe_sha256": recipe_hash(),
        "protocol": protocol, "partitions": partition_stats(metadata, assignment),
        "preprocessing_fitted": False, "rows_dropped": 0, "synthetic_rows_added": 0,
        "split_selected_using_model_scores": False,
        "historical_data_previously_analyzed": True,
        "pristine_prospective_test_claim": False,
        "known_limitations": ["Field cohort has one stress subject/window; no reliable field-only stress generalization estimate",
                              "WESAD and legacy captures were previously analyzed; this split cannot erase historical exposure",
                              "GSR cross-device calibration and 1 Hz snapshot transfer remain unvalidated"],
        "training_rules": ["Fit imputer/scaler/feature-selection on train only, including inside each training CV fold",
                           "Tune architecture/hyperparameters/thresholds using train-fold CV and validation only",
                           "No test-driven threshold/model/feature selection or repeated score-based split selection",
                           "No cross-partition augmentation, resampling, calibration state or window mixing",
                           "Report per-source metrics and participant-level uncertainty, not only pooled window metrics"],
        "outputs_sha256": {str(f.relative_to(stage)).replace("\\", "/"): sha(f.read_bytes()) for f in sorted(stage.rglob("*")) if f.is_file()}}
    (stage / "manifest.json").write_bytes(packed(manifest))
    verify(stage)
    stage.rename(output)
    return verify(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=ROOT / "ai/data/processed/shared-stress/shared-stress-1hz-v1")
    parser.add_argument("--identity-confirmation", type=Path, default=ROOT / "ai/data/collected/annotations/identity-confirmation-2026-12-02.local.json")
    parser.add_argument("--output", type=Path, default=ROOT / "ai/data/processed/shared-stress/grouped-split-v1")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    manifest = verify(args.output) if args.verify_only else build(args.parent, args.identity_confirmation, args.output)
    print(json.dumps({"status": manifest["status"], "audit": manifest["protocol"]["audit"],
        "partitions": {s: {k: manifest["partitions"][s][k] for k in ("windows", "fraction", "labels", "by_cohort_label")}
                       for s in g.PARTITIONS}}, indent=2))


if __name__ == "__main__": main()
