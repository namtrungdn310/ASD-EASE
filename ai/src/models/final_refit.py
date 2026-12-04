"""Final all-data fit after model selection; not another generalization test.

Historical train/validation/test files are preserved. The resulting model has
seen all of them and must not inherit their old evaluation scores as its own.
"""
from __future__ import annotations

from collections import Counter
import importlib.metadata
from pathlib import Path
import time

import joblib
import numpy as np

from src.models import ablation_study_v2 as ablation
from src.models import portable_forest
from src.models import shared_stress_study as study

ROOT = study.ROOT
RUN = ROOT / "models/shared-stress-study-final-refit-v1"
MODEL_VERSION = "shared_stress_all15_wesad_refit_v1"
PARTITIONS = ("train", "validation", "test")


def selection():
    lock = ablation.verify_selection()
    subset, name = lock["selected_feature_set"], lock["selected_model"]
    finalist = study.read_json(ablation.RUN / "finalists" / subset / name / "validation.json")
    if (subset != "A_reference32" or finalist["spec"]["family"] != "extra"
            or finalist["calibration_selected"] != "raw"):
        raise ValueError("This refit recipe supports the locked A32 raw ExtraTrees selection only")
    return {"feature_names": finalist["feature_names"], "spec": finalist["spec"],
        "threshold": lock["threshold"], "calibration": None,
        "selection_lock_sha256": study.sha((ablation.RUN / "development-selection.lock.json").read_bytes())}


def load_all():
    # Historical test is explicitly consumed for fitting, not candidate selection/scoring.
    inputs = [study.load_partition(name) for name in PARTITIONS]
    X = np.vstack([item[0] for item in inputs])
    y = np.concatenate([item[1] for item in inputs])
    rows = [dict(row, original_partition=name) for name, item in zip(PARTITIONS, inputs)
            for row in item[2]]
    if len({r["window_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicated historical window; do not fit duplicated rows")
    if len(X) != len(y) or len(y) != len(rows): raise ValueError("Input rows are not aligned")
    return X, y, rows


def dependencies():
    paths = [Path(__file__), Path(portable_forest.__file__), Path(study.__file__),
             Path(ablation.__file__), ROOT / "src/feature_extraction/shared_projection.py"]
    return {str(path.relative_to(ROOT)): study.sha(path.read_bytes()) for path in paths}


def begin_run(run=RUN):
    chosen = selection()
    manifest = study.read_json(study.SPLIT / "manifest.json")
    # Verify each input's recorded hash before freezing a new all-data fit.
    X, y, rows = load_all()
    old = study.read_json(study.RUN / "diagnostics-v1/diagnosis.json")["protected_hashes_before"]
    if any(study.sha(Path(path).read_bytes()) != digest for path, digest in old.items()):
        raise ValueError("Historical source/model changed")
    plan = {"format": "shared-stress-final-refit-v1", "model_version": MODEL_VERSION,
        "selection": chosen, "dependencies": dependencies(), "seed": study.SEED,
        "feature_version": study.VERSION, "feature_names": list(study.FEATURES),
        "input_files_sha256": manifest["outputs_sha256"],
        "source_split_manifest_sha256": study.sha((study.SPLIT / "manifest.json").read_bytes()),
        "protected_historical_files": old,
        "fit_partitions": list(PARTITIONS), "historical_test_consumed_for_fit": True,
        "independent_test_available_for_this_refit": False,
        "refit_is_new_model_not_original_evaluated_model": True,
        "new_threshold_search": False, "calibration_refit": False,
        "weighting": study.protocol()["weighting"], "upsampling_or_oversampling": False,
        "inference_threads": 1, "production_changed": False,
        "future_real_participant_prefix": "REAL_P", "future_real_participant_start": 4,
        "training_rows": len(y), "class_counts": dict(sorted(Counter(map(str, y)).items())),
        "cohort_counts": dict(sorted(Counter(r["cohort"] for r in rows).items())),
        "subject_counts_by_cohort": {c: len({r['subject_group'] for r in rows if r['cohort']==c})
            for c in sorted({r['cohort'] for r in rows})},
        "packages": {n: importlib.metadata.version(n) for n in ("numpy", "scikit-learn", "joblib")}}
    run = Path(run)
    path = run / "plan.json"
    if path.exists():
        if study.read_json(path) != plan: raise ValueError("Final refit inputs/recipe changed; use a NEW versioned run")
        return check_plan(run)
    if run.exists() and any(run.iterdir()): raise ValueError("Refuse to overwrite previous refit evidence")
    study.write_json(path, plan)
    for relative in plan["dependencies"]:
        target = run / "recipe" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / relative).read_bytes())
    return plan


def check_plan(run=RUN):
    plan = study.read_json(Path(run) / "plan.json")
    if plan["dependencies"] != dependencies(): raise ValueError("Frozen refit recipe changed")
    if plan["selection"] != selection(): raise ValueError("Parent selection changed")
    if plan["source_split_manifest_sha256"] != study.sha((study.SPLIT / "manifest.json").read_bytes()):
        raise ValueError("Historical split changed")
    return plan


def refit_bundle(X, y, rows, chosen):
    if chosen["feature_names"] != list(study.FEATURES) or np.asarray(X).shape != (len(y), 32):
        raise ValueError("Final refit requires the ordered 32-feature input")
    if len(rows) != len(y) or set(map(int, y)) != {0, 1}:
        raise ValueError("Aligned metadata and both labels are required")
    if chosen["spec"]["family"] != "extra" or chosen["calibration"] is not None:
        raise ValueError("Use the preselected raw ExtraTrees recipe")
    if any(int(label) != row["label"] for label, row in zip(y, rows)):
        raise ValueError("Labels differ from source metadata")
    model = study.estimator(chosen["spec"])
    weights = study.training_weights(y, rows)
    with study.threadpool_limits(limits=study.THREADS):
        model.fit(X, y, model__sample_weight=weights)
    model.named_steps["model"].set_params(n_jobs=1)
    return {"pipeline": model, "calibration": None, "threshold": chosen["threshold"],
        "feature_names": list(study.FEATURES), "spec": chosen["spec"],
        "feature_version": study.VERSION, "model_version": MODEL_VERSION,
        "historical_test_consumed_for_fit": True, "independent_test_available": False}


def fit_all(run=RUN):
    run = Path(run)
    plan = check_plan(run)
    if (run / "refit.lock.json").exists(): return verify_refit(run)
    if (run / "model.joblib").exists(): raise ValueError("Interrupted refit evidence exists; preserve it and use another run")
    X, y, rows = load_all()
    start = time.perf_counter()
    bundle = refit_bundle(X, y, rows, plan["selection"])
    # Counts and medians are provenance, not resubstitution accuracy.
    imputer = bundle["pipeline"].named_steps["imputer"]
    report = {"model_version": MODEL_VERSION, "rows_fitted": len(y), "training_seconds": time.perf_counter()-start,
        "original_partition_counts": dict(Counter(r["original_partition"] for r in rows)),
        "fit_window_ids_sha256": study.sha(study.packed([r["window_id"] for r in rows])),
        "feature_count": 32, "effective_feature_count": int(imputer.transform(X[:1]).shape[1]),
        "spec": bundle["spec"], "threshold": bundle["threshold"],
        "calibration": "raw as previously selected; no recalibration on former test",
        "cost_estimate": study.structural_cost(bundle["pipeline"], bundle["spec"]),
        "new_threshold_search": False, "independent_accuracy_claim": False,
        "accuracy_on_training_data_reported": False, "production_changed": False,
        "status": "ALL_CURRENT_DATA_FITTED_NOT_DEPLOYED", "esp_pipeline_validated": False}
    joblib.dump(bundle, run / "model.joblib", compress=3)
    study.write_json(run / "refit_report.json", report)
    lock = {"format": "shared-stress-final-refit-lock-v1", "status": report["status"],
        "plan_sha256": study.sha((run / "plan.json").read_bytes()),
        "model_sha256": study.sha((run / "model.joblib").read_bytes()),
        "report_sha256": study.sha((run / "refit_report.json").read_bytes()),
        "independent_test_available": False, "production_changed": False, "threshold": bundle['threshold']}
    study.write_json(run / "refit.lock.json", lock)
    return verify_refit(run)


def verify_refit(run=RUN):
    run = Path(run)
    check_plan(run)
    lock = study.read_json(run / "refit.lock.json")
    for file, key in (("plan.json", "plan_sha256"), ("model.joblib", "model_sha256"), ("refit_report.json", "report_sha256")):
        if study.sha((run / file).read_bytes()) != lock[key]: raise ValueError("Refit artifact changed: " + file)
    return lock


def load_model(run=RUN):
    verify_refit(run)
    return joblib.load(Path(run) / "model.joblib")  # Locally generated, hash checked above.


def numeric_parity(run=RUN):
    run = Path(run)
    lock = verify_refit(run)
    path = run / "numeric-parity.json"
    if path.exists():
        report = study.read_json(path)
        for relative, digest in report["outputs_sha256"].items():
            if study.sha((run / relative).read_bytes()) != digest: raise ValueError("Native export evidence changed")
        if report["refit_lock_sha256"] != study.sha((run / "refit.lock.json").read_bytes()):
            raise ValueError("Native export belongs to another refit")
        return report
    bundle = load_model(run)
    X, _, _ = load_all()
    rng = np.random.default_rng(study.SEED)
    probes = rng.normal(np.nanmedian(X, axis=0), np.maximum(np.nanstd(X, axis=0), 1e-6), (512,32))
    probes[rng.random(probes.shape)<.08] = np.nan
    vectors = np.vstack((X, probes, np.full((1,32), np.nan)))
    native = portable_forest.run_parity(bundle, vectors, run / "native")
    latency = study.latency_report(bundle, X)
    files = (run / "native/candidate_forest.h", run / "native/parity_main.cpp")
    report = {"refit_lock_sha256": study.sha((run / "refit.lock.json").read_bytes()),
        "numeric_parity_only_not_model_accuracy": True, "native": native, "python_latency": latency,
        "historical_vectors": len(X), "synthetic_numeric_probes": 513,
        "outputs_sha256": {str(file.relative_to(run)): study.sha(file.read_bytes()) for file in files},
        "production_changed": False, "firmware_flashed": False, "full_feature_extractor_ported": False}
    study.write_json(path, report)
    verify_refit(run)
    return report


def verify_preserved_history(run=RUN):
    plan = check_plan(run)
    for file, digest in plan["protected_historical_files"].items():
        if study.sha(Path(file).read_bytes()) != digest: raise ValueError("Protected historical file changed")
    ablation.verify_selection()
    return {"protected_files_unchanged": len(plan["protected_historical_files"]),
            "production_changed": False, "historical_reports_rewritten": False}
