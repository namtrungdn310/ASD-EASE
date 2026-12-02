"""Reproducible offline study for notebooks 07--09. Never deploys to firmware.

Only train folds fit preprocessing/models. Train OOF predictions fit sigmoid
calibration. Validation chooses a frozen candidate; test requires its lock.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import importlib.metadata
import io
import json
import math
from pathlib import Path
import time

import joblib
import numpy as np
from scipy.special import expit, logit
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, brier_score_loss,
    confusion_matrix, f1_score, fbeta_score, log_loss, precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from src.feature_extraction import grouped_split as grouping
from src.feature_extraction.shared_projection import FEATURES, VERSION

ROOT = Path(__file__).resolve().parents[2]
SEED = 20261202
SPLIT = ROOT / "data/processed/shared-stress/grouped-split-v1"
RUN = ROOT / "models/shared-stress-study-v1"
THREADS = 2


def sha(data): return hashlib.sha256(data).hexdigest()
def packed(value): return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("utf-8")
def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(packed(value))
def read_json(path): return json.loads(path.read_bytes())


def specifications():
    """Small, predeclared search space; never expanded after viewing test scores."""
    specs = [{"name": "dummy_prior", "family": "dummy", "params": {}}]
    specs += [{"name": f"lr_c{c}", "family": "logistic", "params": {"C": c}} for c in (.03, .3, 3., 30.)]
    specs += [{"name": f"tree_d{d}", "family": "tree", "params": {"max_depth": d, "min_samples_leaf": 12}} for d in (3, 5)]
    specs += [{"name": f"rf_d{d}", "family": "forest", "params": {"n_estimators": n, "max_depth": d, "min_samples_leaf": 10}} for n, d in ((64, 4), (128, 6))]
    specs += [{"name": "extra_d5", "family": "extra", "params": {"n_estimators": 64, "max_depth": 5, "min_samples_leaf": 10}}]
    specs += [{"name": f"hist_l{l}", "family": "hist", "params": {"max_iter": n, "max_leaf_nodes": l, "max_depth": 4}} for n, l in ((80, 7), (160, 15))]
    specs += [{"name": f"xgb_d{d}", "family": "xgboost", "params": {"n_estimators": n, "max_depth": d}} for n, d in ((96, 3), (160, 4))]
    specs += [{"name": f"cat_d{d}", "family": "catboost", "params": {"iterations": n, "depth": d}} for n, d in ((120, 3), (180, 4))]
    return specs


def protocol():
    return {"format": "shared-stress-study-v1", "seed": SEED, "feature_version": VERSION,
        "feature_names": list(FEATURES), "cv_folds": 5, "threads": THREADS, "candidates": specifications(),
        "imputer": "train-fold median, keep empty columns, append missing indicators",
        "weighting": "sqrt(mean participant rows / participant rows), clipped .5..3; then class-balance using that fold only; mean weight 1",
        "threshold_grid": [round(float(t), 3) for t in np.arange(.1, .901, .02)],
        "ranking": "cohort-equal participant balanced accuracy, then stress F2, then macro F1; resources break quality ties",
        "calibration": "sigmoid on logit(train OOF probability), C=1, unweighted; reject nonpositive slope; no reported in-sample calibration score",
        "threshold": "train OOF only; sigmoid maps the raw threshold, preserving its operating point",
        "edge_screen": {"estimated_readonly_table_bytes_max": 131072, "path_comparisons_max": 4096},
        "test_policy": "locked selected model + dummy only; no refit or reselection after test",
        "historical_exposure": True, "deployment_ready": False}


def begin_run(split=SPLIT, run=RUN):
    # Import the repository verifier without requiring a package install.
    import sys
    repo = ROOT.parent
    if str(repo) not in sys.path: sys.path.insert(0, str(repo))
    from scripts.split_shared_features import verify
    split, run = Path(split).resolve(), Path(run).resolve()
    manifest = verify(split)
    if manifest["feature_names"] != list(FEATURES): raise ValueError("Feature order differs")
    packages = ("numpy", "scipy", "scikit-learn", "joblib", "xgboost", "catboost")
    plan = {"protocol": protocol(), "split_path": str(split), "split_sha256": sha((split / "manifest.json").read_bytes()),
        "recipe_sha256": sha(Path(__file__).read_bytes()),
        "packages": {name: importlib.metadata.version(name) for name in packages}}
    path = run / "plan.json"
    if path.exists():
        if read_json(path) != plan: raise ValueError("Study inputs/recipe changed; create a NEW run directory")
    else:
        if run.exists() and any(run.iterdir()): raise ValueError("Refuse to overwrite an existing study directory")
        write_json(path, plan)
    return plan


def check_run(run=RUN):
    plan = read_json(Path(run) / "plan.json")
    if plan["recipe_sha256"] != sha(Path(__file__).read_bytes()): raise ValueError("Study code changed after protocol freeze")
    split = Path(plan["split_path"])
    if sha((split / "manifest.json").read_bytes()) != plan["split_sha256"]: raise ValueError("Split manifest changed")
    return plan


def load_partition(name, run=RUN):
    if name not in grouping.PARTITIONS: raise ValueError("Unknown partition")
    run = Path(run)
    plan = check_run(run)
    if name == "test": verify_lock(run)
    split = Path(plan["split_path"])
    expected = read_json(split / "manifest.json")["outputs_sha256"]
    payloads = {}
    for filename in ("X.csv", "y.csv", "windows.jsonl"):
        payload = (split / name / filename).read_bytes()
        if sha(payload) != expected[name + "/" + filename]: raise ValueError("Partition checksum mismatch")
        payloads[filename] = payload
    reader = csv.DictReader(io.StringIO(payloads["X.csv"].decode("utf-8")))
    if reader.fieldnames != list(FEATURES): raise ValueError("Only the 32 declared features may enter X")
    X = np.array([[float(r[k]) if r[k] else np.nan for k in FEATURES] for r in reader])
    y = np.array([int(r["label"]) for r in csv.DictReader(io.StringIO(payloads["y.csv"].decode("utf-8")))])
    rows = [json.loads(line) for line in payloads["windows.jsonl"].splitlines()]
    if not len(X) == len(y) == len(rows): raise ValueError("Partition rows are misaligned")
    if any(int(target) != r["label"] for target, r in zip(y, rows)): raise ValueError("Metadata/target mismatch")
    if name == "test" and not (run / "test_access.json").exists():
        write_json(run / "test_access.json", {"selection_lock_sha256": sha((run / "selection.lock.json").read_bytes()),
            "reason": "first evaluation after immutable validation selection", "refit_performed": False})
    return X, y, rows


def group_ids(rows):
    groups = grouping.components(rows)
    owner = {r["window_id"]: c["component_id"] for c in groups for r in c["rows"]}
    return np.array([owner[r["window_id"]] for r in rows])


def folds(X, y, rows):
    groups = group_ids(rows)
    result = list(StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED).split(X, y, groups))
    assigned = np.zeros(len(y), dtype=int)
    for train, held in result:
        if set(groups[train]) & set(groups[held]): raise ValueError("Inner-CV group leakage")
        if len(np.unique(y[train])) != 2: raise ValueError("Train fold lacks a class")
        assigned[held] += 1
    if not np.all(assigned == 1): raise ValueError("OOF rows must be predicted exactly once")
    return result


def training_weights(y, rows):
    people = [r["subject_group"] for r in rows]
    counts = Counter(people)
    mean = len(y) / len(counts)
    weights = np.array([np.clip(np.sqrt(mean / counts[s]), .5, 3.) for s in people])
    total = weights.sum()
    for label in (0, 1):
        mask = y == label
        weights[mask] *= total / (2 * weights[mask].sum())
    return weights / weights.mean()


def estimator(spec):
    params, family = spec["params"], spec["family"]
    if family == "dummy": model = DummyClassifier(strategy="prior")
    elif family == "logistic": model = LogisticRegression(**params, max_iter=3000, random_state=SEED)
    elif family == "tree": model = DecisionTreeClassifier(**params, random_state=SEED)
    elif family == "forest": model = RandomForestClassifier(**params, random_state=SEED, n_jobs=THREADS)
    elif family == "extra": model = ExtraTreesClassifier(**params, random_state=SEED, n_jobs=THREADS)
    elif family == "hist": model = HistGradientBoostingClassifier(**params, learning_rate=.06, l2_regularization=2., early_stopping=False, random_state=SEED)
    elif family == "xgboost":
        from xgboost import XGBClassifier
        model = XGBClassifier(**params, learning_rate=.05, reg_lambda=5., min_child_weight=5,
            subsample=1., colsample_bytree=1., objective="binary:logistic", eval_metric="logloss",
            tree_method="hist", device="cpu", n_jobs=THREADS, random_state=SEED)
    elif family == "catboost":
        from catboost import CatBoostClassifier
        model = CatBoostClassifier(**params, learning_rate=.05, l2_leaf_reg=5., loss_function="Logloss",
            random_seed=SEED, thread_count=THREADS, verbose=False, allow_writing_files=False, task_type="CPU")
    else: raise ValueError("Unknown model family")
    return Pipeline([("imputer", SimpleImputer(strategy="median", keep_empty_features=True, add_indicator=True)),
                     ("scaler", StandardScaler() if family == "logistic" else "passthrough"), ("model", model)])


def probability(model, X):
    with threadpool_limits(limits=THREADS):
        values = np.asarray(model.predict_proba(X)[:, 1], dtype=float)
    if values.shape != (len(X),) or not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
        raise ValueError("Invalid probability")
    return values


def metrics(y, prob, threshold=.5):
    y, prob = np.asarray(y), np.asarray(prob)
    pred = prob >= threshold
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    positive, negative = int(tp + fn), int(tn + fp)
    recalls = [tp / positive] if positive else []
    if negative: recalls.append(tn / negative)
    ece = 0.
    for i in range(10):
        mask = (prob >= i / 10) & ((prob < (i + 1) / 10) if i < 9 else (prob <= 1))
        if mask.any(): ece += mask.mean() * abs(float(y[mask].mean() - prob[mask].mean()))
    return {"rows": len(y), "positive": positive, "negative": negative,
        "accuracy": float(accuracy_score(y, pred)), "balanced_accuracy": float(np.mean(recalls)),
        "macro_f1": float(f1_score(y, pred, labels=[0, 1], average="macro", zero_division=0)),
        "stress_f1": float(f1_score(y, pred, zero_division=0)) if positive else None,
        "stress_f2": float(fbeta_score(y, pred, beta=2, zero_division=0)) if positive else None,
        "stress_recall": float(recall_score(y, pred, zero_division=0)) if positive else None,
        "stress_precision": float(precision_score(y, pred, zero_division=0)) if positive else None,
        "false_positive_rate": float(fp / negative) if negative else None,
        "pr_auc": float(average_precision_score(y, prob)) if positive and negative else None,
        "roc_auc": float(roc_auc_score(y, prob)) if positive and negative else None,
        "brier": float(brier_score_loss(y, prob)), "log_loss": float(log_loss(y, prob, labels=[0, 1])),
        "ece_10bins": float(ece), "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]]}


def grouped_metrics(y, prob, rows, threshold):
    subjects, cohorts = {}, {}
    people = sorted({r["subject_group"] for r in rows})
    for person in people:
        indices = np.array([i for i, r in enumerate(rows) if r["subject_group"] == person])
        subjects[person] = {**metrics(y[indices], prob[indices], threshold), "cohort": rows[int(indices[0])]["cohort"]}
    for cohort in sorted({r["cohort"] for r in rows}):
        indices = np.array([i for i, r in enumerate(rows) if r["cohort"] == cohort])
        members = [v for v in subjects.values() if v["cohort"] == cohort]
        cohorts[cohort] = {**metrics(y[indices], prob[indices], threshold), "participants": len(members),
            "participant_balanced_accuracy": float(np.mean([v["balanced_accuracy"] for v in members]))}
    return {"overall": metrics(y, prob, threshold), "by_subject": subjects, "by_cohort": cohorts,
        "cohort_equal_participant_balanced_accuracy": float(np.mean([v["participant_balanced_accuracy"] for v in cohorts.values()]))}


def rank(report):
    overall = report["overall"]
    return (report["cohort_equal_participant_balanced_accuracy"], overall["stress_f2"] or 0., overall["macro_f1"])


def choose_threshold(y, prob, rows):
    people = {person: np.array([i for i, r in enumerate(rows) if r["subject_group"] == person])
              for person in {r["subject_group"] for r in rows}}
    cohorts = {person: rows[int(indices[0])]["cohort"] for person, indices in people.items()}
    best = None
    for threshold in protocol()["threshold_grid"]:
        pred = prob >= threshold
        by_cohort = defaultdict(list)
        for person, indices in people.items():
            recalls = [float(np.mean(pred[indices][y[indices] == c] == c)) for c in (0, 1) if np.any(y[indices] == c)]
            by_cohort[cohorts[person]].append(float(np.mean(recalls)))
        balanced = float(np.mean([np.mean(values) for values in by_cohort.values()]))
        tp, tn = np.sum(pred & (y == 1)), np.sum(~pred & (y == 0))
        fp, fn = np.sum(pred & (y == 0)), np.sum(~pred & (y == 1))
        f2 = float(5 * tp / (5 * tp + 4 * fn + fp)) if 5 * tp + 4 * fn + fp else 0.
        f1p = float(2 * tp / (2 * tp + fp + fn)) if 2 * tp + fp + fn else 0.
        f1n = float(2 * tn / (2 * tn + fp + fn)) if 2 * tn + fp + fn else 0.
        score = (balanced, f2, (f1p + f1n) / 2, -abs(threshold - .5))
        if best is None or score > best[0]: best = (score, threshold)
    return best[1], grouped_metrics(y, prob, rows, best[1])


def platt_fit(y, oof):
    calibration = LogisticRegression(C=1., max_iter=1000, random_state=SEED)
    calibration.fit(logit(np.clip(oof, 1e-6, 1 - 1e-6)).reshape(-1, 1), y)
    a, b = float(calibration.coef_[0, 0]), float(calibration.intercept_[0])
    return {"slope": a, "intercept": b} if a > 0 else None


def calibrate(prob, params):
    if params is None: return np.asarray(prob)
    return expit(params["slope"] * logit(np.clip(prob, 1e-6, 1 - 1e-6)) + params["intercept"])


def cv_candidate(spec, run=RUN):
    run = Path(run)
    check_run(run)
    folder = run / "cv" / spec["name"]
    result_path = folder / "result.json"
    if result_path.exists():
        saved = read_json(result_path)
        if saved["spec"] != spec or sha((folder / "oof.npy").read_bytes()) != saved["oof_sha256"]:
            raise ValueError("Cached CV artifact differs")
        return saved
    if (run / "selection.lock.json").exists(): raise ValueError("Cannot train candidates after selection lock")
    X, y, rows = load_partition("train", run)
    oof = np.full(len(y), np.nan)
    fold_reports, start = [], time.perf_counter()
    for index, (train, held) in enumerate(folds(X, y, rows)):
        fitted = estimator(spec)
        train_rows = [rows[i] for i in train]
        with threadpool_limits(limits=THREADS):
            options = {} if spec["family"] == "dummy" else {"model__sample_weight": training_weights(y[train], train_rows)}
            fitted.fit(X[train], y[train], **options)
        oof[held] = probability(fitted, X[held])
        fold_reports.append({"fold": index + 1, "train_rows": len(train), "held_rows": len(held),
            "train_groups": sorted(set(group_ids(rows)[train])), "held_groups": sorted(set(group_ids(rows)[held])),
            "held_subjects": sorted({rows[i]["subject_group"] for i in held}),
            "imputer_fit_rows": len(train), "preprocessing_fit_on_held": False})
    if not np.isfinite(oof).all(): raise ValueError("Missing OOF predictions")
    if spec["family"] == "dummy": threshold, report = .5, grouped_metrics(y, oof, rows, .5)
    else: threshold, report = choose_threshold(y, oof, rows)
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / "oof.npy", oof, allow_pickle=False)
    result = {"spec": spec, "threshold_raw": threshold, "train_oof_selection_metrics": report,
        "folds": fold_reports, "elapsed_seconds": time.perf_counter() - start,
        "oof_sha256": sha((folder / "oof.npy").read_bytes()),
        "interpretation": "Train OOF used for selection/thresholds; not an unbiased final performance estimate"}
    write_json(result_path, result)
    return result


def cv_table(run=RUN):
    import pandas as pd
    records = []
    for spec in specifications():
        path = Path(run) / "cv" / spec["name"] / "result.json"
        if not path.exists(): continue
        report = read_json(path)
        metrics_ = report["train_oof_selection_metrics"]
        records.append({"model": spec["name"], "family": spec["family"], "threshold": report["threshold_raw"],
            "cohort_person_ba": metrics_["cohort_equal_participant_balanced_accuracy"],
            **{k: metrics_["overall"][k] for k in ("macro_f1", "stress_f1", "stress_recall", "false_positive_rate", "pr_auc", "brier")},
            "train_seconds": report["elapsed_seconds"]})
    return pd.DataFrame(records).sort_values(["cohort_person_ba", "stress_f1"], ascending=False)


def family_winners(run=RUN):
    check_run(run)
    winners = {}
    for spec in specifications():
        result = read_json(Path(run) / "cv" / spec["name"] / "result.json")
        family = spec["family"]
        if family not in winners or rank(result["train_oof_selection_metrics"]) > rank(winners[family]["train_oof_selection_metrics"]):
            winners[family] = result
    return list(winners.values())


def structural_cost(pipe, spec):
    """Conservative compact-table estimate, NOT measured ESP RAM/latency."""
    model, family = pipe.named_steps["model"], spec["family"]
    nodes, comparisons, trees, estimated = 0, 0, 0, 0
    if family == "logistic": estimated = int((len(model.coef_[0]) * 4 + 1) * 4)
    elif family == "dummy": estimated = 8
    elif family in ("tree", "forest", "extra"):
        estimators = [model] if family == "tree" else model.estimators_
        nodes = sum(t.tree_.node_count for t in estimators)
        comparisons = sum(t.tree_.max_depth for t in estimators)
        trees, estimated = len(estimators), nodes * 24
    elif family == "hist":
        predictors = [t for iteration in model._predictors for t in iteration]
        nodes = sum(len(t.nodes) for t in predictors)
        comparisons = sum(int(np.max(t.nodes["depth"])) for t in predictors)
        trees, estimated = len(predictors), nodes * 24
    elif family == "xgboost":
        dumps = [json.loads(t) for t in model.get_booster().get_dump(dump_format="json")]
        def size(node, depth=0):
            children = [size(c, depth + 1) for c in node.get("children", [])]
            return 1 + sum(c[0] for c in children), max([depth] + [c[1] for c in children])
        sizes = [size(t) for t in dumps]
        nodes, comparisons = sum(t[0] for t in sizes), sum(t[1] for t in sizes)
        trees, estimated = len(sizes), nodes * 24
    elif family == "catboost":
        depths = [int(round(math.log2(v))) for v in model.get_tree_leaf_counts()]
        trees = len(depths)
        nodes = sum(2 ** (d + 1) - 1 for d in depths)
        comparisons = sum(depths)
        estimated = sum(d * 12 + 2 ** d * 8 for d in depths)
    # Imputer/scaler constants and missing-indicator mapping, plus sigmoid parameters.
    estimated += len(FEATURES) * 24 + 128
    bounds = protocol()["edge_screen"]
    return {"trees": trees, "nodes": nodes, "path_comparisons": comparisons,
        "estimated_readonly_table_bytes": estimated,
        "passes_structural_screen": estimated <= bounds["estimated_readonly_table_bytes_max"] and comparisons <= bounds["path_comparisons_max"],
        "estimate_only": True, "esp_runtime_measured": False}


def fit_family(winner, run=RUN):
    run = Path(run)
    check_run(run)
    spec = winner["spec"]
    folder = run / "finalists" / spec["name"]
    report_path = folder / "validation.json"
    if report_path.exists():
        result = read_json(report_path)
        if sha((folder / "model.joblib").read_bytes()) != result["model_sha256"]:
            raise ValueError("Finalist checksum mismatch")
        return result
    if (run / "selection.lock.json").exists(): raise ValueError("Cannot refit after selection lock")
    X, y, rows = load_partition("train", run)
    vx, vy, vrows = load_partition("validation", run)
    pipe = estimator(spec)
    with threadpool_limits(limits=THREADS):
        options = {} if spec["family"] == "dummy" else {"model__sample_weight": training_weights(y, rows)}
        pipe.fit(X, y, **options)
    oof_path = run / "cv" / spec["name"] / "oof.npy"
    if sha(oof_path.read_bytes()) != winner["oof_sha256"]: raise ValueError("OOF cache changed")
    calibration = None if spec["family"] == "dummy" else platt_fit(y, np.load(oof_path, allow_pickle=False))
    raw = probability(pipe, vx)
    raw_threshold = winner["threshold_raw"]
    variants = {"raw": {"threshold": raw_threshold, "report": grouped_metrics(vy, raw, vrows, raw_threshold)}}
    if calibration is not None:
        calibrated = calibrate(raw, calibration)
        threshold = float(calibrate(np.array([raw_threshold]), calibration)[0])
        if not np.array_equal(raw >= raw_threshold, calibrated >= threshold):
            raise ValueError("Sigmoid must preserve the train-chosen operating point")
        variants["sigmoid"] = {"threshold": threshold, "report": grouped_metrics(vy, calibrated, vrows, threshold)}
    # Calibration choice uses validation probability quality, not its labels for fitting.
    chosen = min(variants, key=lambda name: (variants[name]["report"]["overall"]["log_loss"],
                                           variants[name]["report"]["overall"]["brier"], name))
    bundle = {"pipeline": pipe, "calibration": calibration if chosen == "sigmoid" else None,
              "threshold": variants[chosen]["threshold"], "feature_names": list(FEATURES), "spec": spec}
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, folder / "model.joblib", compress=3)
    prediction = calibrate(raw, bundle["calibration"])
    np.save(folder / "validation_prob.npy", prediction, allow_pickle=False)
    result = {"spec": spec, "calibration_selected": chosen, "calibration_train_only": True,
        "validation_used_in_fit": False, "variants": variants, "validation_report": variants[chosen]["report"],
        "threshold": bundle["threshold"], "cost": structural_cost(pipe, spec),
        "model_sha256": sha((folder / "model.joblib").read_bytes()),
        "validation_prob_sha256": sha((folder / "validation_prob.npy").read_bytes()),
        "joblib_file_bytes": (folder / "model.joblib").stat().st_size,
        "fit_rows": len(y), "fit_partition": "train", "test_accessed": False}
    write_json(report_path, result)
    return result


def validation_table(run=RUN):
    import pandas as pd
    records = []
    for path in sorted((Path(run) / "finalists").glob("*/validation.json")):
        result = read_json(path)
        report = result["validation_report"]
        records.append({"model": result["spec"]["name"], "family": result["spec"]["family"],
            "calibration": result["calibration_selected"], "threshold": result["threshold"],
            "cohort_person_ba": report["cohort_equal_participant_balanced_accuracy"],
            **{k: report["overall"][k] for k in ("macro_f1", "stress_f1", "stress_recall", "stress_precision", "false_positive_rate", "pr_auc", "brier", "log_loss")},
            "estimated_table_KiB": result["cost"]["estimated_readonly_table_bytes"] / 1024,
            "edge_screen": result["cost"]["passes_structural_screen"]})
    return pd.DataFrame(records).sort_values(["cohort_person_ba", "stress_f1"], ascending=False)


def lock_selection(run=RUN):
    run = Path(run)
    check_run(run)
    if (run / "selection.lock.json").exists(): return verify_lock(run)
    if (run / "test_access.json").exists(): raise ValueError("Test was opened before locking selection")
    results = [read_json(run / "finalists" / w["spec"]["name"] / "validation.json") for w in family_winners(run)]
    candidates = [r for r in results if r["spec"]["family"] != "dummy"]
    def key(r):
        score = rank(r["validation_report"])
        # Complexity and probability quality decide only when headline quality ties.
        return (*score, -r["validation_report"]["overall"]["log_loss"], -r["cost"]["estimated_readonly_table_bytes"])
    best = max(candidates, key=key)
    eligible = [r for r in candidates if r["cost"]["passes_structural_screen"]]
    edge = max(eligible, key=key) if eligible else None
    dummy = next(r for r in results if r["spec"]["family"] == "dummy")
    lock = {"format": "shared-stress-selection-lock-v1", "plan_sha256": sha((run / "plan.json").read_bytes()),
        "selected": best["spec"]["name"], "selected_model_sha256": best["model_sha256"],
        "selected_threshold": best["threshold"], "edge_candidate": edge["spec"]["name"] if edge else None,
        "baseline": dummy["spec"]["name"], "baseline_model_sha256": dummy["model_sha256"],
        "selection_source": "validation only, no test predictions", "deployment_ready": False,
        "validation_report_sha256": {r["spec"]["name"]: sha((run / "finalists" / r["spec"]["name"] / "validation.json").read_bytes()) for r in results}}
    write_json(run / "selection.lock.json", lock)
    return verify_lock(run)


def verify_lock(run=RUN):
    run = Path(run)
    check_run(run)
    path = run / "selection.lock.json"
    if not path.exists(): raise ValueError("Test is locked: finish validation selection first")
    lock = read_json(path)
    if sha((run / "plan.json").read_bytes()) != lock["plan_sha256"]: raise ValueError("Plan changed after lock")
    for name, digest in lock["validation_report_sha256"].items():
        if sha((run / "finalists" / name / "validation.json").read_bytes()) != digest:
            raise ValueError("Validation selection evidence changed")
    for name, digest in ((lock["selected"], lock["selected_model_sha256"]), (lock["baseline"], lock["baseline_model_sha256"])):
        if sha((run / "finalists" / name / "model.joblib").read_bytes()) != digest: raise ValueError("Locked model changed")
    return lock


def load_bundle(name, run=RUN):
    run = Path(run)
    report = read_json(run / "finalists" / name / "validation.json")
    path = run / "finalists" / name / "model.joblib"
    if sha(path.read_bytes()) != report["model_sha256"]: raise ValueError("Model checksum mismatch")
    # Only these locally generated, checksum-verified artifacts are trusted.
    return joblib.load(path)


def predict_bundle(bundle, X):
    return calibrate(probability(bundle["pipeline"], X), bundle["calibration"])


def evaluate_locked_test(run=RUN):
    run = Path(run)
    lock = verify_lock(run)
    path = run / "test_report.json"
    if path.exists():
        saved = read_json(path)
        if saved["selection_lock_sha256"] != sha((run / "selection.lock.json").read_bytes()): raise ValueError("Test report is for another lock")
        if sha((run / "test_prob.npy").read_bytes()) != saved["prediction_sha256"]: raise ValueError("Test prediction checksum mismatch")
        return saved
    X, y, rows = load_partition("test", run)
    bundle = load_bundle(lock["selected"], run)
    baseline = load_bundle(lock["baseline"], run)
    prediction = predict_bundle(bundle, X)
    np.save(run / "test_prob.npy", prediction, allow_pickle=False)
    result = {"selected": lock["selected"], "threshold": bundle["threshold"],
        "selection_lock_sha256": sha((run / "selection.lock.json").read_bytes()),
        "selected_report": grouped_metrics(y, prediction, rows, bundle["threshold"]),
        "baseline_report": grouped_metrics(y, predict_bundle(baseline, X), rows, baseline["threshold"]),
        "prediction_sha256": sha((run / "test_prob.npy").read_bytes()),
        "test_used_for_fit": False, "reselection_after_test": False, "deployment_ready": False,
        "limitation": "Previously analyzed historical data; THCS has one stress subject/window; not clinical validation"}
    write_json(path, result)
    return result


def group_bootstrap(y, prob, rows, threshold, iterations=1000):
    groups = group_ids(rows)
    by_cohort = defaultdict(set)
    for group, row in zip(groups, rows): by_cohort[row["cohort"]].add(group)
    indices = {group: np.flatnonzero(groups == group) for group in np.unique(groups)}
    rng = np.random.default_rng(SEED)
    collected = defaultdict(list)
    for _ in range(iterations):
        sampled = np.concatenate([indices[group] for cohort in sorted(by_cohort)
            for group in rng.choice(sorted(by_cohort[cohort]), size=len(by_cohort[cohort]), replace=True)])
        report = metrics(y[sampled], prob[sampled], threshold)
        for key in ("balanced_accuracy", "stress_f1", "stress_recall", "false_positive_rate", "brier"):
            if report[key] is not None: collected[key].append(report[key])
    return {"method": "percentile 95%, recording-component resampling within each cohort; NOT independent-window bootstrap",
        "independent_components": len(np.unique(groups)), "iterations": iterations,
        "intervals": {key: [float(v) for v in np.quantile(values, [.025, .975])] for key, values in collected.items()},
        "limitation": "Few clusters; intervals are descriptive and do not establish population-level accuracy"}


def latency_report(bundle, X, iterations=200):
    batch = X[:1]
    for _ in range(20): predict_bundle(bundle, batch)
    elapsed = []
    for _ in range(iterations):
        start = time.perf_counter_ns(); predict_bundle(bundle, batch)
        elapsed.append((time.perf_counter_ns() - start) / 1e6)
    return {"platform": "laptop Python CPU, single observation including preprocessing and sigmoid",
        "iterations": iterations, "median_ms": float(np.median(elapsed)), "p95_ms": float(np.quantile(elapsed, .95)),
        "esp_runtime_measured": False, "end_to_end_latency_measured": False}
