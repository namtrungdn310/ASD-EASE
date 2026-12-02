"""Build an immutable offline candidate, not training or firmware deployment."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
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
import numpy as np
from src.feature_extraction import shared_projection as p
from scripts.apply_dataset_annotations import verify as verify_annotations
from scripts.rebuild_device_dataset import read_batches

CONTRACT = ROOT / "ai/contracts/shared_stress_1hz_v1.json"
CSV_COLUMNS = ("window_id", "source", "cohort", "subject_id", "recording_id", "segment_id",
               "window_start_ms", "window_end_ms", "label", *p.FEATURES)


def sha(data): return hashlib.sha256(data).hexdigest()
def packed(obj): return (json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
def fingerprint(obj): return sha(packed(obj))


class Builder:
    def __init__(self):
        self.features, self.windows, self.observations, self.sources = [], [], [], []
        self.segments = []
        self.inputs = {}

    def input_file(self, path, expected=None):
        path = path.resolve()
        data = path.read_bytes()
        digest = sha(data)
        if expected is not None and digest != expected:
            raise ValueError(f"Source checksum mismatch: {path.name}")
        self.inputs[str(path)] = digest
        return data

    def add_segment(self, *, source, cohort, subject, recording, segment, label, rows,
                    source_kind, label_method, original_interval=None):
        if not rows: raise ValueError("No completed bins in a declared segment")
        start, end = rows[0]["end_ms"] - p.BIN_MS, rows[-1]["end_ms"]
        self.segments.append(dict(source=source, subject_id=subject, recording_id=recording,
                                  segment_id=segment, label=label, bin_count=len(rows),
                                  start_ms=start, end_ms=end, original_interval=original_interval))
        for left, right in p.spans(start, end):
            window = [r for r in rows if left < r["end_ms"] <= right]
            identity = [source, subject, recording, segment, left, right]
            wid = fingerprint(identity)
            features = p.extract(window, left, right)
            base = dict(window_id=wid, source=source, cohort=cohort, subject_id=subject,
                        recording_id=recording, segment_id=segment, window_start_ms=left,
                        window_end_ms=right, label=label)
            self.features.append({**base, **features})
            expected = math.ceil((right - left) / p.BIN_MS)
            observed = {name: sum(r[name] is not None for r in window) for name in p.CHANNELS}
            absent = sum(not any(r[c + "_source_count"] for c in p.CHANNELS) for r in window)
            self.windows.append({**base, "feature_version": p.VERSION,
                "span_ms": right - left, "short_window": right - left < p.WINDOW_MS,
                "expected_bins": expected, "observed_bins": observed, "empty_bins": absent,
                "source_observation_counts": {c: sum(r[c + "_source_count"] for r in window) for c in p.CHANNELS},
                "max_snapshot_gap_ms": max((r.get("previous_snapshot_gap_ms", 0) for r in window), default=0) if source == "DEVICE" else None,
                "missing_feature_count": sum(v is None for v in features.values()),
                "gsr_baseline_ready_bins": sum(r["gsr_baseline_ready"] for r in window),
                "gsr_unit": "absolute_log_ratio_to_causal_baseline",
                "gsr_source_kind": source_kind, "device_transfer_validated": False,
                "label_method": label_method, "subject_group": source + ":" + subject,
                "session_group": recording, "hr_independent_beats_known": False,
                "hr_acquisition_age_known": source == "WESAD",
                "hr_input_support_ms": 10000 if source == "WESAD" else None,
                "raw_sensor_samples_reconstructed": False})

    def add_device(self, bundle):
        audit = verify_annotations(bundle)
        raw = self.input_file(bundle / "raw_captures.jsonl", audit["annotated_sha256"])
        # The verified annotation audit is also frozen as provenance, without names/health notes.
        self.input_file(bundle / "annotation_manifest.json")
        batches = [b for _, b in read_batches(raw)]
        cohorts = {subject: cohort for cohort, subjects in audit["cohorts"].items() for subject in subjects}
        states = defaultdict(dict)
        for b in sorted(batches, key=lambda b: (b["subject_id"], b["device_id"], b["session_id"] or "", b["window_start_ms"])):
            samples = b["samples"]
            times = [s["timestamp_ms"] for s in samples]
            channels = {}
            for name, field in (("gsr", "gsr_raw"), ("hr", "hr_bpm"), ("ax", "ax"), ("ay", "ay"), ("az", "az")):
                options = {"minimum": 0, "maximum": 4095} if name == "gsr" else {}
                channels[name] = p.bin_channel(times, [s[field] for s in samples], **options)
            rows = p.combine_channels(channels)
            by_end = {r["end_ms"]: r for r in rows}
            for i, timestamp in enumerate(times):
                end = (timestamp // p.BIN_MS + 1) * p.BIN_MS
                row = by_end[end]
                row["snapshot_first_ms"] = min(timestamp, row.get("snapshot_first_ms", timestamp))
                row["snapshot_last_ms"] = timestamp
                row["previous_snapshot_gap_ms"] = max(row.get("previous_snapshot_gap_ms", 0), timestamp - times[i-1] if i else 0)
            key = (b["subject_id"], b["device_id"], b["session_id"])
            p.relative_gsr(rows, states[key])
            # Unknown session IDs are kept batch-scoped, never presumed one continuous recording.
            if b["session_id"] is None: states.pop(key, None)
            recording = fingerprint(["DEVICE", b["device_id"], b["session_id"],
                                     b["batch_number"] if b["session_id"] is None else None])
            for r in rows:
                self.observations.append(dict(source="DEVICE", subject_id=b["subject_id"],
                    recording_id=recording, segment_id=str(b["batch_number"]), **r))
            self.add_segment(source="DEVICE", cohort=cohorts[b["subject_id"]], subject=b["subject_id"],
                recording=recording, segment=str(b["batch_number"]), label=b["label"], rows=rows,
                source_kind="grove_adc12_uncalibrated", label_method="owner_corrected_capture_context",
                original_interval=[times[0], times[-1]])
        self.sources.append({"source": "DEVICE", "feature_version": p.VERSION,
            "preprocessing_version": p.PREPROCESSING,
            "input_evidence": "verified_for_declared_projection",
            "annotated_raw_sha256": audit["annotated_sha256"], "source_raw_sha256": audit["source_sha256"],
            "batches": len(batches), "snapshots": sum(len(b["samples"]) for b in batches),
            "participant_identity_across_cohorts_verified": False})

    def add_wesad(self, normalized, hr_review):
        self.input_file(hr_review / "report.json")
        subjects = sorted((normalized / "signals").glob("S*"), key=lambda d: int(d.name[1:]))
        if not subjects: raise ValueError("No normalized WESAD subjects found")
        for folder in subjects:
            subject = folder.name
            metadata = json.loads(self.input_file(folder / "metadata.json"))
            if metadata["normalization_version"] != "wesad-normalization-v1":
                raise ValueError("Unexpected normalization recipe")
            channels = {}
            for name, filename in (("gsr", "eda_us.csv"), ("ax", "acc_x_ms2.csv"),
                                   ("ay", "acc_y_ms2.csv"), ("az", "acc_z_ms2.csv")):
                data = self.input_file(folder / filename, metadata["output_sha256"][filename])
                array = np.loadtxt(io.BytesIO(data), delimiter=",", skiprows=1, ndmin=2)
                if array.shape[1] != 2: raise ValueError("Unexpected normalized channel columns")
                channels[name] = p.bin_channel(array[:, 0], array[:, 1], **({"minimum": 0} if name == "gsr" else {}))
            comparison = self.input_file(hr_review / subject / "comparison_published.csv")
            hr_rows = list(csv.DictReader(io.StringIO(comparison.decode("utf-8-sig"))))
            # Explicit whitelist: ECG, errors and labels in this file are not prediction inputs.
            channels["hr"] = p.bin_channel([float(r["time_ms"]) for r in hr_rows],
                [float(r["msptd_gated_bpm"]) if r["msptd_gated_bpm"] else None for r in hr_rows], available_at_end=True)
            rows = p.relative_gsr(p.combine_channels(channels))
            recording = "WESAD:" + subject
            for r in rows:
                self.observations.append(dict(source="WESAD", subject_id=subject, recording_id=recording, **r))
            labels = self.input_file(folder / "labels.csv", metadata["output_sha256"]["labels.csv"])
            intervals = list(csv.DictReader(io.StringIO(labels.decode("utf-8-sig"))))
            for index, interval in enumerate(intervals):
                code = int(interval["source_label_code"])
                if code not in (1, 2, 3): continue
                left, right = float(interval["start_ms"]), float(interval["end_ms"])
                # Each full second must lie entirely in the same protocol condition.
                selected = [dict(r) for r in rows if r["end_ms"] - p.BIN_MS >= left and r["end_ms"] <= right]
                # MSPTD needs the previous 10s; don't import a previous label's HR.
                for r in selected:
                    if r["end_ms"] - 10000 < left: r["hr"] = None
                self.add_segment(source="WESAD", cohort="wesad", subject=subject, recording=recording,
                    segment=str(index) + ":" + str(code), label=int(code == 2), rows=selected,
                    source_kind="empatica_eda_microsiemens", label_method="study_protocol_binary_1_3_vs_2",
                    original_interval=[left, right])
        self.sources.append({"source": "WESAD", "feature_version": p.VERSION,
            "preprocessing_version": p.PREPROCESSING, "input_evidence": "verified_for_declared_projection",
            "subject_codes": len(subjects), "hr": "causal_msptdfastv2_gated_not_ecg",
            "label_mapping": {"1": 0, "2": 1, "3": 0}, "other_labels": "retained_in_observations_not_labeled_windows"})


def recipe_hash():
    return fingerprint({str(path.relative_to(ROOT)): sha(path.read_bytes()) for path in
        (Path(__file__), ROOT / "ai/src/feature_extraction/shared_projection.py", CONTRACT)})


def verify(output):
    manifest = json.loads((output / "manifest.json").read_bytes())
    for relative, digest in manifest["outputs_sha256"].items():
        if sha((output / relative).read_bytes()) != digest:
            raise ValueError("Output checksum mismatch: " + relative)
    return manifest


def build(bundle, normalized, hr_review, output):
    output = output.resolve()
    if output.exists():
        manifest = verify(output)
        if manifest["recipe_sha256"] != recipe_hash():
            raise ValueError("Recipe changed; choose a NEW output directory, do not overwrite evidence")
        requested = {"device_bundle": str(bundle.resolve()), "normalized": str(normalized.resolve()),
                     "hr_review": str(hr_review.resolve())}
        if requested != manifest["source_paths"]: raise ValueError("Different source paths; choose a NEW output directory")
        for filename, digest in manifest["inputs_sha256"].items():
            if sha(Path(filename).read_bytes()) != digest: raise ValueError("Source changed; choose a NEW output directory")
        return manifest
    contract_bytes = CONTRACT.read_bytes()
    contract = json.loads(contract_bytes)
    if contract["feature_names"] != list(p.FEATURES): raise ValueError("Contract feature order differs")
    builder = Builder()
    builder.add_device(bundle)
    print("DEVICE projection complete", flush=True)
    builder.add_wesad(normalized, hr_review)
    print("WESAD projection complete", flush=True)
    for s in builder.sources: s["feature_contract_sha256"] = sha(contract_bytes)
    from src.feature_extraction.feature_contract import require_training_compatibility
    compatibility = require_training_compatibility(builder.sources)
    ids = [r["window_id"] for r in builder.features]
    if len(set(ids)) != len(ids): raise ValueError("Duplicate window IDs")
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".shared-features-", dir=output.parent))
    try:
        with (staging / "dataset.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, CSV_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(builder.features)
        for filename, rows in (("windows.jsonl", builder.windows), ("observations.jsonl", builder.observations),
                               ("segments.jsonl", builder.segments)):
            with (staging / filename).open("wb") as stream:
                for row in rows: stream.write(packed(row))
        (staging / "contract.json").write_bytes(contract_bytes)
        # Freeze the recipe, not participant notes or models, beside its outputs.
        (staging / "shared_projection.py").write_bytes((ROOT / "ai/src/feature_extraction/shared_projection.py").read_bytes())
        (staging / "prepare_shared_features.py").write_bytes(Path(__file__).read_bytes())
        counts = Counter((r["cohort"], str(r["label"])) for r in builder.features)
        manifest = {"format": p.VERSION, "feature_version": p.VERSION, "preprocessing_version": p.PREPROCESSING,
            "feature_contract_sha256": sha(contract_bytes), "feature_names": list(p.FEATURES),
            "feature_count": len(p.FEATURES), "recipe_sha256": recipe_hash(), "sources": builder.sources,
            "inputs_sha256": builder.inputs, "source_paths": {"device_bundle": str(bundle.resolve()),
                "normalized": str(normalized.resolve()), "hr_review": str(hr_review.resolve())},
            "projection_compatibility": compatibility, "status": "CANDIDATE_NOT_TRAINED",
            "physiological_transfer_validated": False, "deployment_ready": False,
            "train_validation_test_created": False, "window_count": len(builder.features),
            "windows_by_cohort_label": {c: {l: n for (cohort, l), n in counts.items() if cohort == c}
                                       for c in sorted({c for c, _ in counts})},
            "subject_codes_by_cohort": {c: sorted({r["subject_id"] for r in builder.features if r["cohort"] == c})
                                       for c in sorted({r["cohort"] for r in builder.features})},
            "short_windows": sum(w["short_window"] for w in builder.windows),
            "windows_with_empty_bins": sum(w["empty_bins"] > 0 for w in builder.windows),
            "windows_with_missing_features": sum(w["missing_feature_count"] > 0 for w in builder.windows),
            "outputs_sha256": {path.name: sha(path.read_bytes()) for path in sorted(staging.iterdir())}}
        (staging / "manifest.json").write_bytes(packed(manifest))
        staging.rename(output)
    except BaseException:
        # Preserve interrupted evidence for diagnosis; never delete a data directory.
        raise
    return verify(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-bundle", type=Path, default=ROOT / "ai/data/collected/imports/field-annotations-v1")
    parser.add_argument("--normalized", type=Path, default=ROOT / "ai/data/interim/wesad/normalized-v1")
    parser.add_argument("--hr-review", type=Path, default=ROOT / "ai/data/interim/wesad/hr-published-review-v1")
    parser.add_argument("--output", type=Path, default=ROOT / "ai/data/processed/shared-stress/shared-stress-1hz-v1")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    report = verify(args.output) if args.verify_only else build(args.device_bundle, args.normalized, args.hr_review, args.output)
    print(json.dumps({key: report[key] for key in ("status", "window_count", "windows_by_cohort_label",
        "short_windows", "windows_with_empty_bins", "windows_with_missing_features", "deployment_ready")}, indent=2))


if __name__ == "__main__": main()
