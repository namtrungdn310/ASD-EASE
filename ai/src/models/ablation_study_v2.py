"""Notebook 12: isolated development-only A/B/C ablation, never old-test scoring."""
from __future__ import annotations

from fractions import Fraction
import importlib.metadata
from pathlib import Path
import time

import joblib
import numpy as np
import pandas as pd

from src.models import shared_stress_study as v1
from src.models import stable_threshold

ROOT = v1.ROOT
RUN = ROOT / "models/shared-stress-study-v2-ablation"
CONTRACT = ROOT / "contracts/prospective_study_v2.json"


def feature_sets():
    configuration = v1.read_json(CONTRACT)["development_feature_ablations"]
    result = {}
    for name, config in configuration.items():
        excluded = config["exclude"]
        if len(excluded) != len(set(excluded)) or not set(excluded) <= set(v1.FEATURES):
            raise ValueError("Unknown or duplicate excluded feature")
        names = [f for f in v1.FEATURES if f not in excluded]
        if len(names) != config["expected_count"]: raise ValueError("Ablation feature count mismatch")
        result[name] = {"feature_names": names, "indices": [list(v1.FEATURES).index(f) for f in names],
            "excluded": excluded, "count": len(names)}
    return result


def dependency_hashes():
    paths = (Path(__file__), Path(v1.__file__), Path(stable_threshold.__file__), CONTRACT,
             ROOT / "src/feature_extraction/grouped_split.py", ROOT / "src/feature_extraction/shared_projection.py")
    return {str(p.relative_to(ROOT)): v1.sha(p.read_bytes()) for p in paths}


def frozen_protocol():
    return {"format": "shared-stress-development-ablation-v2", "feature_sets": feature_sets(),
        "candidate_specs": v1.specifications(), "seed": v1.SEED, "fold_count": 5,
        "threshold_grid": v1.protocol()["threshold_grid"], "threshold_ranking": "exact Fraction cohort/person BA, F2, macro F1; distance to .5; lower threshold",
        "fit_scope": "old train only; preprocessing within each train fold",
        "validation_role": "reused development validation, not independent proof; choose calibration and development candidate",
        "old_test_policy": "no loader, predictions or metrics in this experiment",
        "class_and_person_weights": v1.protocol()["weighting"],
        "calibration": "train OOF only; validation log-loss chooses raw/sigmoid; threshold mapped monotonically",
        "missing_indicators": "kept as in v1; B/C remove direct availability only, not all potential missingness proxies",
        "controlled_ablation": "ExtraTrees64/depth5/leaf10 for all three feature sets; report both fixed .5 and train-selected thresholds",
        "development_selection": "exact validation cohort/person BA, F2, macro F1; then log-loss, table estimate, stable candidate ID",
        "deployment_ready": False, "new_independent_test_available": False,
        "new_participants_collected": 0}


def begin_run(run=RUN):
    run = Path(run)
    v1.verify_lock()  # Read-only preservation check, not a source of selection scores.
    v1.check_run()
    X, y, rows = v1.load_partition("train")
    splits = [{"train": a.tolist(), "held": b.tolist()} for a, b in v1.folds(X, y, rows)]
    plan = {"protocol": frozen_protocol(), "dependencies": dependency_hashes(),
        "v1_plan_sha256": v1.sha((v1.RUN / "plan.json").read_bytes()),
        "v1_selection_lock_sha256": v1.sha((v1.RUN / "selection.lock.json").read_bytes()),
        "split_manifest_sha256": v1.sha((v1.SPLIT / "manifest.json").read_bytes()),
        "folds_sha256": v1.sha(v1.packed(splits)),
        "packages": {name: importlib.metadata.version(name) for name in
                     ("numpy", "scipy", "scikit-learn", "joblib", "xgboost", "catboost")}}
    path = run / "plan.json"
    if path.exists():
        if v1.read_json(path) != plan: raise ValueError("Ablation protocol/input changed; use a NEW run directory")
        check_run(run)
        return plan
    if run.exists() and any(run.iterdir()): raise ValueError("Refuse to overwrite existing ablation evidence")
    v1.write_json(run / "folds.json", splits)
    v1.write_json(path, plan)
    archive = run / "recipe"
    archive.mkdir()
    for relative in plan["dependencies"]:
        destination = archive / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / relative).read_bytes())
    return plan


def check_run(run=RUN):
    run = Path(run)
    plan = v1.read_json(run / "plan.json")
    if plan["dependencies"] != dependency_hashes(): raise ValueError("Frozen ablation recipe changed")
    if v1.sha((run / "folds.json").read_bytes()) != plan["folds_sha256"]: raise ValueError("Inner folds changed")
    if v1.sha((v1.RUN / "plan.json").read_bytes()) != plan["v1_plan_sha256"]: raise ValueError("v1 plan changed")
    if v1.sha((v1.RUN / "selection.lock.json").read_bytes()) != plan["v1_selection_lock_sha256"]: raise ValueError("v1 selection changed")
    if v1.sha((v1.SPLIT / "manifest.json").read_bytes()) != plan["split_manifest_sha256"]: raise ValueError("Source split changed")
    return plan


def load_development(partition, run=RUN):
    # Reject before any source file is opened. There is deliberately no v2 test API.
    if partition not in ("train", "validation"):
        raise ValueError("Ablation v2 allows train/validation only; historical test scoring is forbidden")
    check_run(run)
    return v1.load_partition(partition)


def validate_spec(feature_set, spec):
    if feature_set not in feature_sets(): raise ValueError("Unknown feature set")
    if spec not in v1.specifications(): raise ValueError("Model configuration was not predeclared")


def exact_rank(score):
    return tuple(Fraction(score[name]) for name in
        ("cohort_person_ba_exact", "stress_f2_exact", "macro_f1_exact"))


def fold_indices(run=RUN):
    return [(np.array(f["train"], dtype=int), np.array(f["held"], dtype=int))
            for f in v1.read_json(Path(run) / "folds.json")]


def cv_candidate(feature_set, spec, run=RUN):
    run = Path(run)
    validate_spec(feature_set, spec)
    check_run(run)
    folder = run / "cv" / feature_set / spec["name"]
    if (folder / "result.json").exists():
        result = v1.read_json(folder / "result.json")
        if result["spec"] != spec or result["feature_set"] != feature_set:
            raise ValueError("Cached configuration differs")
        if v1.sha((folder / "oof.npy").read_bytes()) != result["oof_sha256"]:
            raise ValueError("OOF cache changed")
        return result
    if (run / "development-selection.lock.json").exists(): raise ValueError("Selection locked; no new fitting")
    full, y, rows = load_development("train", run)
    selected = feature_sets()[feature_set]
    X = full[:, selected["indices"]]
    groups = v1.group_ids(rows)
    predicted_count = np.zeros(len(y), dtype=int)
    oof = np.full(len(y), np.nan)
    fold_reports, start = [], time.perf_counter()
    for index, (training, held) in enumerate(fold_indices(run), 1):
        if set(groups[training]) & set(groups[held]): raise ValueError("Inner-CV group overlap")
        model = v1.estimator(spec)
        with v1.threadpool_limits(limits=v1.THREADS):
            options = {} if spec["family"] == "dummy" else {"model__sample_weight": v1.training_weights(y[training], [rows[i] for i in training])}
            model.fit(X[training], y[training], **options)
        oof[held] = v1.probability(model, X[held])
        predicted_count[held] += 1
        fold_reports.append({"fold": index, "train_rows": len(training), "held_rows": len(held),
            "train_groups": sorted(set(groups[training])), "held_groups": sorted(set(groups[held])),
            "preprocessing_fit_rows": len(training), "held_used_for_fit": False})
    if not np.all(predicted_count == 1) or not np.isfinite(oof).all(): raise ValueError("Incomplete OOF coverage")
    grid = [.5] if spec["family"] == "dummy" else frozen_protocol()["threshold_grid"]
    threshold, score = stable_threshold.select_threshold(y, oof, rows, grid)
    result = {"feature_set": feature_set, "spec": spec, "selected_feature_names": selected["feature_names"],
        "threshold_raw": threshold, "exact_score": score,
        "train_oof_selection_report": v1.grouped_metrics(y, oof, rows, threshold),
        "fold_reports": fold_reports, "elapsed_seconds": time.perf_counter() - start,
        "validation_used_in_fit": False, "historical_test_loaded": False,
        "interpretation": "OOF train reused for selection; not an unbiased final generalization score"}
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / "oof.npy", oof, allow_pickle=False)
    result["oof_sha256"] = v1.sha((folder / "oof.npy").read_bytes())
    v1.write_json(folder / "result.json", result)
    return result


def cv_table(run=RUN, feature_set=None):
    records = []
    for subset in feature_sets():
        if feature_set is not None and subset != feature_set: continue
        for spec in v1.specifications():
            path = Path(run) / "cv" / subset / spec["name"] / "result.json"
            if not path.exists(): continue
            result = v1.read_json(path)
            report = result["train_oof_selection_report"]
            records.append({"feature_set": subset, "model": spec["name"], "family": spec["family"],
                "features": len(result["selected_feature_names"]), "threshold": result["threshold_raw"],
                "cohort_person_ba": report["cohort_equal_participant_balanced_accuracy"],
                **{k: report["overall"][k] for k in ("macro_f1", "stress_f1", "stress_recall", "false_positive_rate", "brier")},
                "train_seconds": result["elapsed_seconds"]})
    return pd.DataFrame(records).sort_values(["cohort_person_ba", "stress_f1"], ascending=False)


def family_winners(feature_set, run=RUN):
    check_run(run)
    winners = {}
    for spec in v1.specifications():
        result = v1.read_json(Path(run) / "cv" / feature_set / spec["name"] / "result.json")
        family = spec["family"]
        if family not in winners or exact_rank(result["exact_score"]) > exact_rank(winners[family]["exact_score"]):
            winners[family] = result
    return list(winners.values())


def predict_bundle(bundle, full_X):
    full_X = np.asarray(full_X)
    if full_X.ndim != 2 or full_X.shape[1] != len(v1.FEATURES):
        raise ValueError("Expected the declared full 32-column base input before selection")
    indices = [list(v1.FEATURES).index(name) for name in bundle["feature_names"]]
    return v1.calibrate(v1.probability(bundle["pipeline"], full_X[:, indices]), bundle["calibration"])


def adjusted_cost(pipe, spec, feature_count):
    result = v1.structural_cost(pipe, spec)
    result["estimated_readonly_table_bytes"] -= (len(v1.FEATURES) - feature_count) * 24
    limits = v1.protocol()["edge_screen"]
    result["passes_structural_screen"] = (result["estimated_readonly_table_bytes"] <= limits["estimated_readonly_table_bytes_max"]
        and result["path_comparisons"] <= limits["path_comparisons_max"])
    return result


def fit_family(feature_set, winner, run=RUN):
    run = Path(run)
    spec = winner["spec"]
    validate_spec(feature_set, spec)
    if winner["feature_set"] != feature_set: raise ValueError("Winner belongs to another subset")
    check_run(run)
    folder = run / "finalists" / feature_set / spec["name"]
    path = folder / "validation.json"
    if path.exists():
        result = v1.read_json(path)
        for file, digest in (("model.joblib", result["model_sha256"]), ("validation_prob.npy", result["prediction_sha256"])):
            if v1.sha((folder / file).read_bytes()) != digest: raise ValueError("Cached finalist changed")
        return result
    if (run / "development-selection.lock.json").exists(): raise ValueError("Cannot refit after development lock")
    full, y, rows = load_development("train", run)
    vx, vy, vrows = load_development("validation", run)
    selected = feature_sets()[feature_set]
    indices = selected["indices"]
    model = v1.estimator(spec)
    with v1.threadpool_limits(limits=v1.THREADS):
        options = {} if spec["family"] == "dummy" else {"model__sample_weight": v1.training_weights(y, rows)}
        model.fit(full[:, indices], y, **options)
    oof_path = run / "cv" / feature_set / spec["name"] / "oof.npy"
    if v1.sha(oof_path.read_bytes()) != winner["oof_sha256"]: raise ValueError("OOF changed before calibration")
    calibration = None if spec["family"] == "dummy" else v1.platt_fit(y, np.load(oof_path, allow_pickle=False))
    raw = v1.probability(model, vx[:, indices])
    threshold = winner["threshold_raw"]
    variants = {"raw": {"threshold": threshold, "report": v1.grouped_metrics(vy, raw, vrows, threshold)}}
    if calibration is not None:
        calibrated = v1.calibrate(raw, calibration)
        mapped = float(v1.calibrate(np.array([threshold]), calibration)[0])
        if not np.array_equal(raw >= threshold, calibrated >= mapped): raise ValueError("Calibration changed operating classes")
        variants["sigmoid"] = {"threshold": mapped, "report": v1.grouped_metrics(vy, calibrated, vrows, mapped)}
    chosen = min(variants, key=lambda n: (variants[n]["report"]["overall"]["log_loss"], variants[n]["report"]["overall"]["brier"], n))
    bundle = {"pipeline": model, "calibration": calibration if chosen == "sigmoid" else None,
        "threshold": variants[chosen]["threshold"], "feature_names": selected["feature_names"],
        "base_feature_names": list(v1.FEATURES), "feature_set": feature_set, "spec": spec}
    probability = predict_bundle(bundle, vx)
    _, exact_score = stable_threshold.select_threshold(vy, probability, vrows, [bundle["threshold"]])
    result = {"feature_set": feature_set, "feature_names": selected["feature_names"], "spec": spec,
        "calibration_selected": chosen, "variants": variants, "threshold": bundle["threshold"],
        "validation_report": variants[chosen]["report"], "validation_exact_score": exact_score,
        "fixed_raw_05_report": v1.grouped_metrics(vy, raw, vrows, .5),
        "cost": adjusted_cost(model, spec, selected["count"]),
        "effective_features_after_imputation": int(model.named_steps["imputer"].transform(full[:1, indices]).shape[1]),
        "fit_rows": len(y), "fit_partition": "train", "calibration_fit_partition": "train OOF only",
        "validation_used_for_fit": False, "test_loaded": False, "deployment_ready": False}
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, folder / "model.joblib", compress=3)
    np.save(folder / "validation_prob.npy", probability, allow_pickle=False)
    result["model_sha256"] = v1.sha((folder / "model.joblib").read_bytes())
    result["prediction_sha256"] = v1.sha((folder / "validation_prob.npy").read_bytes())
    v1.write_json(path, result)
    return result


def validation_table(run=RUN):
    records = []
    for path in sorted((Path(run) / "finalists").glob("*/*/validation.json")):
        result = v1.read_json(path)
        report = result["validation_report"]
        records.append({"feature_set": result["feature_set"], "features": len(result["feature_names"]),
            "model": result["spec"]["name"], "family": result["spec"]["family"],
            "calibration": result["calibration_selected"], "threshold": result["threshold"],
            "cohort_person_ba": report["cohort_equal_participant_balanced_accuracy"],
            **{k: report["overall"][k] for k in ("macro_f1", "stress_f1", "stress_recall", "false_positive_rate", "pr_auc", "brier")},
            "estimated_KiB": result["cost"]["estimated_readonly_table_bytes"] / 1024,
            "edge_screen": result["cost"]["passes_structural_screen"]})
    return pd.DataFrame(records).sort_values(["cohort_person_ba", "stress_f1"], ascending=False)


def controlled_extra_table(run=RUN):
    records = []
    for subset in feature_sets():
        path = Path(run) / "finalists" / subset / "extra_d5" / "validation.json"
        result = v1.read_json(path)
        for operating_point, report in (("fixed_raw_0.5", result["fixed_raw_05_report"]), ("train_selected", result["validation_report"])):
            records.append({"feature_set": subset, "features": len(result["feature_names"]),
                "model": "extra_d5", "operating_point": operating_point,
                "cohort_person_ba": report["cohort_equal_participant_balanced_accuracy"],
                **{k: report["overall"][k] for k in ("macro_f1", "stress_recall", "false_positive_rate", "brier")}})
    return pd.DataFrame(records)


def verify_selection(run=RUN):
    run = Path(run)
    check_run(run)
    path = run / "development-selection.lock.json"
    if not path.exists(): raise ValueError("Development selection is not locked")
    lock = v1.read_json(path)
    if lock["plan_sha256"] != v1.sha((run / "plan.json").read_bytes()): raise ValueError("Plan changed after selection")
    for relative, digest in lock["evidence_sha256"].items():
        if v1.sha((run / relative).read_bytes()) != digest: raise ValueError("Locked ablation evidence changed")
    return lock


def select_development_candidate(run=RUN):
    run = Path(run)
    check_run(run)
    if (run / "development-selection.lock.json").exists(): return verify_selection(run)
    results, evidence = [], {}
    for subset in feature_sets():
        for spec in v1.specifications():
            cv_path = run / "cv" / subset / spec["name"]
            for file in (cv_path / "result.json", cv_path / "oof.npy"):
                evidence[str(file.relative_to(run)).replace("\\", "/")] = v1.sha(file.read_bytes())
        for winner in family_winners(subset, run):
            name = winner["spec"]["name"]
            path = run / "finalists" / subset / name / "validation.json"
            result = v1.read_json(path)
            results.append(result)
            for file in (path, path.parent / "model.joblib", path.parent / "validation_prob.npy"):
                evidence[str(file.relative_to(run)).replace("\\", "/")] = v1.sha(file.read_bytes())
    def key(result):
        return (*exact_rank(result["validation_exact_score"]), -result["validation_report"]["overall"]["log_loss"],
                -result["cost"]["estimated_readonly_table_bytes"])
    candidates = [r for r in results if r["spec"]["family"] != "dummy"]
    # Stable enumeration resolves any completely identical ranking.
    best = max(candidates, key=key)
    eligible = [r for r in candidates if r["cost"]["passes_structural_screen"]]
    edge = max(eligible, key=key) if eligible else None
    lock = {"status": "DEVELOPMENT_SELECTION_ONLY_NEEDS_NEW_HOLDOUT", "selected_feature_set": best["feature_set"],
        "selected_model": best["spec"]["name"], "threshold": best["threshold"],
        "edge_candidate": [edge["feature_set"], edge["spec"]["name"]] if edge else None,
        "plan_sha256": v1.sha((run / "plan.json").read_bytes()), "evidence_sha256": evidence,
        "ranking_source": "reused development validation only", "old_test_scored": False,
        "new_independent_test_available": False, "deployment_ready": False, "production_changed": False}
    v1.write_json(run / "development-selection.lock.json", lock)
    return verify_selection(run)


def load_bundle(feature_set, model_name, run=RUN):
    path = Path(run) / "finalists" / feature_set / model_name
    result = v1.read_json(path / "validation.json")
    if v1.sha((path / "model.joblib").read_bytes()) != result["model_sha256"]: raise ValueError("Model file changed")
    return joblib.load(path / "model.joblib")  # Locally generated artifact, verified above.
