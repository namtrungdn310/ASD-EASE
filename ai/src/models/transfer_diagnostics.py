"""Post-test diagnostics only. Never trains, changes labels or tunes a threshold."""
from __future__ import annotations

from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.models import shared_stress_study as study


def diagnostic_context(run=study.RUN):
    run = Path(run)
    lock = study.verify_lock(run)
    if not (run / "test_report.json").is_file() or not (run / "test_access.json").is_file():
        raise ValueError("Diagnostics require an already evaluated, acknowledged historical test")
    report = study.read_json(run / "test_report.json")
    if report["selection_lock_sha256"] != study.sha((run / "selection.lock.json").read_bytes()):
        raise ValueError("Test report and model lock differ")
    if study.sha((run / "test_prob.npy").read_bytes()) != report["prediction_sha256"]:
        raise ValueError("Recorded test predictions changed")
    split = Path(study.check_run(run)["split_path"])
    parent = study.ROOT / "data/processed/shared-stress/shared-stress-1hz-v1"
    parent_manifest = study.read_json(parent / "manifest.json")
    split_manifest = study.read_json(split / "manifest.json")
    if study.sha((parent / "manifest.json").read_bytes()) != split_manifest["parent_manifest_sha256"]:
        raise ValueError("Unexpected feature parent")
    # Confirm the observation stream and source metadata used in this analysis.
    for filename in ("observations.jsonl", "windows.jsonl", "dataset.csv", "contract.json"):
        if study.sha((parent / filename).read_bytes()) != parent_manifest["outputs_sha256"][filename]:
            raise ValueError("Feature source checksum differs: " + filename)
    bundle_path = Path(parent_manifest["source_paths"]["device_bundle"])
    annotation = study.read_json(bundle_path / "annotation_manifest.json")
    if study.sha((bundle_path / "raw_captures.jsonl").read_bytes()) != annotation["annotated_sha256"]:
        raise ValueError("Annotated capture checksum differs")
    if study.sha((bundle_path / "source_raw_captures.jsonl").read_bytes()) != annotation["source_sha256"]:
        raise ValueError("Original capture checksum differs")
    return {"run": run, "lock": lock, "test_report": report, "parent": parent,
            "parent_manifest": parent_manifest, "bundle_path": bundle_path, "annotation": annotation}


def protected_hashes(context):
    run, parent = context["run"], context["parent"]
    paths = [run / "plan.json", run / "selection.lock.json", run / "test_report.json", run / "test_prob.npy",
             run / "finalists" / context["lock"]["selected"] / "model.joblib", parent / "manifest.json",
             context["bundle_path"] / "raw_captures.jsonl", context["bundle_path"] / "source_raw_captures.jsonl"]
    paths += sorted((study.ROOT / "edge_firmware/include/processing").glob("*.h"))
    paths += sorted((study.ROOT / "models/production").glob("*.json"))
    split = Path(study.check_run(run)["split_path"])
    paths += [p for p in split.rglob("*") if p.is_file()]
    return {str(p): study.sha(p.read_bytes()) for p in paths}


def field_case(context):
    X, y, rows = study.load_partition("test", context["run"])
    indices = [i for i, r in enumerate(rows) if r["cohort"] == "field" and y[i] == 1]
    if len(indices) != 1: raise ValueError("This historical diagnostic expects exactly one field positive window")
    i = indices[0]
    meta = rows[i]
    batches = [json.loads(line) for line in (context["bundle_path"] / "raw_captures.jsonl").read_bytes().splitlines()]
    batch = next(b for b in batches if b["subject_id"] == meta["subject_id"] and str(b["batch_number"]) == meta["segment_id"])
    originals = [json.loads(line) for line in (context["bundle_path"] / "source_raw_captures.jsonl").read_bytes().splitlines()]
    original = next(b for b in originals if b["batch_number"] == batch["batch_number"])
    samples = pd.DataFrame(batch["samples"])
    gsr = samples.gsr_raw.dropna().to_numpy(float)
    prediction = np.load(context["run"] / "test_prob.npy", allow_pickle=False)[i]
    summary = {"subject_id": meta["subject_id"], "batch_number": batch["batch_number"],
        "label": batch["label"], "context": batch["context"], "original_label": original["label"],
        "original_context": original["context"], "label_corrected_by_owner": batch["label"] != original["label"],
        "label_evidence": "explicit owner field note; not model-derived; no standardized severity score recorded",
        "prediction": float(prediction), "threshold": context["lock"]["selected_threshold"],
        "span_ms": meta["span_ms"], "observed_bins": meta["observed_bins"], "expected_bins": meta["expected_bins"],
        "empty_bins": meta["empty_bins"], "max_snapshot_gap_ms": meta["max_snapshot_gap_ms"],
        "gsr_adc_min": float(np.min(gsr)), "gsr_adc_max": float(np.max(gsr)),
        "gsr_adc_std": float(np.std(gsr)), "gsr_adc_unique": int(len(np.unique(gsr))),
        "gsr_adc_rail_samples": int(np.sum((gsr == 0) | (gsr == 4095))),
        "hr_acquisition_age_known": meta["hr_acquisition_age_known"],
        "raw_ppg_or_rr_available": False, "contact_verified": False,
        "not_a_sensor_failure_diagnosis": True}
    return {"summary": summary, "metadata": meta, "X": X[i:i+1], "samples": samples}


def distribution_tables(context):
    summaries, label_tables = [], []
    train_X, _, _ = study.load_partition("train", context["run"])
    lower, upper = np.nanquantile(train_X, [.01, .99], axis=0)
    for partition in ("train", "validation", "test"):
        X, y, rows = study.load_partition(partition, context["run"])
        for cohort in sorted({r["cohort"] for r in rows}):
            mask = np.array([r["cohort"] == cohort for r in rows])
            people = len({r["subject_group"] for r in rows if r["cohort"] == cohort})
            for j, name in enumerate(study.FEATURES):
                observed = X[mask, j]; observed = observed[np.isfinite(observed)]
                summaries.append({"partition": partition, "cohort": cohort, "feature": name,
                    "windows": int(mask.sum()), "people": people, "observed": len(observed),
                    "p10": float(np.quantile(observed, .1)) if len(observed) else None,
                    "median": float(np.median(observed)) if len(observed) else None,
                    "p90": float(np.quantile(observed, .9)) if len(observed) else None,
                    "outside_train_p01_p99_fraction": float(np.mean((observed < lower[j]) | (observed > upper[j]))) if len(observed) else None})
            if partition == "train":
                for label in (0, 1):
                    selected = mask & (y == label)
                    if not selected.any(): continue
                    label_tables.append({"cohort": cohort, "label": label, "windows": int(selected.sum()),
                        "people": len({rows[i]["subject_id"] for i in np.flatnonzero(selected)}),
                        **{name: float(np.nanmedian(X[selected, list(study.FEATURES).index(name)])) for name in
                           ("hr_observed_ratio", "gsr_change_mean", "gsr_change_std")}})
    return pd.DataFrame(summaries), pd.DataFrame(label_tables)


def path_contributions(bundle, X):
    """Exact root-to-leaf probability changes, NOT SHAP or causal attribution."""
    pipe = bundle["pipeline"]
    model = pipe.named_steps["model"]
    if not hasattr(model, "estimators_") or not all(hasattr(t, "tree_") for t in model.estimators_):
        raise ValueError("This decomposition supports sklearn binary tree forests")
    transformed = np.asarray(pipe[:-1].transform(X), dtype=np.float32)
    if len(transformed) != 1: raise ValueError("Explain one window at a time")
    names = list(study.FEATURES) + ["missing:" + study.FEATURES[i] for i in pipe.named_steps["imputer"].indicator_.features_]
    contributions, baseline = np.zeros(len(names)), 0.
    for estimator in model.estimators_:
        tree = estimator.tree_
        def prob(node):
            values = tree.value[node, 0]
            return float(values[1] / values.sum())
        node = 0
        baseline += prob(node)
        while tree.children_left[node] >= 0:
            feature = int(tree.feature[node])
            child = int(tree.children_left[node] if float(transformed[0, feature]) <= float(tree.threshold[node]) else tree.children_right[node])
            contributions[feature] += prob(child) - prob(node)
            node = child
    baseline /= len(model.estimators_)
    contributions /= len(model.estimators_)
    raw = float(study.probability(pipe, X)[0])
    reconstructed = float(baseline + contributions.sum())
    if abs(raw - reconstructed) > 2e-12: raise ValueError("Probability decomposition does not reconstruct the forest")
    rows = []
    for feature, value, change in zip(names, transformed[0], contributions):
        if feature.startswith("missing:") or feature in ("hr_observed_bins", "hr_observed_ratio"):
            kind = "availability"
        elif feature.startswith("hr_"): kind = "hr_values"
        elif feature.startswith("gsr_"): kind = "gsr_relative"
        else: kind = "acceleration"
        rows.append({"feature": feature, "model_input": float(value), "probability_change": float(change), "group": kind})
    return pd.DataFrame(rows).sort_values("probability_change"), {"root_probability": float(baseline),
        "reconstructed_raw_probability": reconstructed, "raw_probability": raw,
        "reconstruction_error": abs(raw-reconstructed), "causal_explanation": False,
        "calibrated_probability": float(study.calibrate(np.array([raw]), bundle["calibration"])[0])}


def trace_baselines(observations):
    """Independent reconstruction of the frozen five-bin baseline for diagnostics."""
    states, events, observed_count = {}, [], 0
    for row in observations:
        key = (row["source"], row["subject_id"], row["recording_id"])
        state = states.setdefault(key, {"last_valid": None, "initial": [], "baseline": None})
        value = row["gsr"]
        relative = None
        if value is not None and value > 0:
            last = state["last_valid"]
            if last is not None and row["end_ms"] - last > 30000:
                state.update(initial=[], baseline=None)
            if state["baseline"] is None:
                state["initial"].append((row["end_ms"], value))
                if len(state["initial"]) == 5:
                    state["baseline"] = float(np.median([v for _, v in state["initial"]]))
                    events.append({"source": row["source"], "subject_id": row["subject_id"],
                        "recording_id": row["recording_id"], "segment_id": row.get("segment_id"),
                        "support_start_ms": state["initial"][0][0] - 1000, "ready_at_ms": row["end_ms"],
                        "baseline": state["baseline"]})
            if state["baseline"] is not None: relative = abs(float(np.log(value/state["baseline"])))
            state["last_valid"] = row["end_ms"]
        stored = row["gsr_change"]
        if (relative is None) != (stored is None): raise ValueError("Stored baseline availability differs")
        if relative is not None and not np.isclose(relative, stored, atol=1e-12, rtol=1e-12):
            raise ValueError("Stored relative GSR differs from replay")
        if row["gsr_baseline_ready"] != (state["baseline"] is not None): raise ValueError("Baseline flag differs")
        observed_count += 1
    return events, observed_count


def baseline_table(context):
    path = context["parent"] / "observations.jsonl"
    with path.open(encoding="utf-8") as stream:
        events, count = trace_baselines(json.loads(line) for line in stream if line.strip())
    batches = [json.loads(line) for line in (context["bundle_path"] / "raw_captures.jsonl").read_bytes().splitlines()]
    batch_lookup = {str(b["batch_number"]): b for b in batches}
    cohort_lookup = {subject: cohort for cohort, subjects in context["annotation"]["cohorts"].items() for subject in subjects}
    normalized = Path(context["parent_manifest"]["source_paths"]["normalized"])
    intervals = {}
    for event in events:
        if event["source"] == "DEVICE":
            batch = batch_lookup[event["segment_id"]]
            event.update(cohort=cohort_lookup[event["subject_id"]], baseline_unit="ADC12",
                source_condition=str(batch["label"]) + ":" + batch["context"],
                independent_rest_baseline_documented=False)
        else:
            subject = event["subject_id"]
            if subject not in intervals:
                label_path = normalized / "signals" / subject / "labels.csv"
                metadata = study.read_json(normalized / "signals" / subject / "metadata.json")
                if study.sha(label_path.read_bytes()) != metadata["output_sha256"]["labels.csv"]:
                    raise ValueError("WESAD label provenance changed")
                intervals[subject] = list(csv.DictReader(label_path.open(encoding="utf-8", newline="")))
            conditions = {r["source_label_code"] for r in intervals[subject]
                if float(r["start_ms"]) < event["ready_at_ms"] and float(r["end_ms"]) > event["support_start_ms"]}
            event.update(cohort="wesad", baseline_unit="microsiemens",
                source_condition="WESAD_SOURCE_CODE:" + ",".join(sorted(conditions)),
                independent_rest_baseline_documented=conditions == {"1"})
    return pd.DataFrame(events), count


def paired_label_support(context):
    result = []
    for split in ("train", "validation", "test"):
        _, _, rows = study.load_partition(split, context["run"])
        for cohort in sorted({r["cohort"] for r in rows}):
            subjects = defaultdict(set)
            for row in rows:
                if row["cohort"] == cohort: subjects[row["subject_id"]].add(row["label"])
            result.append({"partition": split, "cohort": cohort, "people": len(subjects),
                "people_with_both_labels": sum(labels == {0,1} for labels in subjects.values()),
                "people_with_stress": sum(1 in labels for labels in subjects.values()),
                "people_only_non_stress": sum(labels == {0} for labels in subjects.values())})
    return pd.DataFrame(result)


def save_diagnostics(context, before):
    case = field_case(context)
    distributions, labels = distribution_tables(context)
    baselines, observation_count = baseline_table(context)
    bundle = study.load_bundle(context["lock"]["selected"], context["run"])
    contributions, reconstruction = path_contributions(bundle, case["X"])
    support = paired_label_support(context)
    after = protected_hashes(context)
    if before != after: raise ValueError("A protected source/model/threshold/production file changed during diagnostics")
    output = context["run"] / "diagnostics-v1"
    output.mkdir(exist_ok=True)
    distributions.to_csv(output / "feature_distributions.csv", index=False)
    labels.to_csv(output / "train_label_associations.csv", index=False)
    baselines.to_csv(output / "baseline_initialization.csv", index=False)
    contributions.to_csv(output / "case_probability_path.csv", index=False)
    support.to_csv(output / "paired_label_support.csv", index=False)
    summary = {"status": "POST_TEST_DIAGNOSTICS_ONLY", "selected": context["lock"]["selected"],
        "case": case["summary"], "path_decomposition": reconstruction,
        "contribution_by_group": {k: float(v) for k, v in contributions.groupby("group").probability_change.sum().items()},
        "baseline_replay_observations": observation_count, "baseline_events": len(baselines),
        "baseline_initialization_by_cohort_condition": baselines.groupby(["cohort","source_condition"]).size().rename("events").reset_index().to_dict(orient="records"),
        "unavailable_evidence": ["calibrated ADC-to-conductance mapping", "historical electrode contact/placement stability",
            "independent rest reference before each field condition", "raw RED/IR or fresh-beat timestamps", "standardized field stress severity instrument"],
        "hypotheses_not_proven_causes": ["baseline protocol/domain mismatch", "HR availability proxy learned from laboratory missingness", "label construct mismatch"],
        "protected_hashes_before": before, "protected_hashes_after": after,
        "protected_inputs_unchanged": before == after, "model_fitted": False, "threshold_tuned": False,
        "labels_changed": False, "deployment_ready": False}
    study.write_json(output / "diagnosis.json", summary)
    return summary
