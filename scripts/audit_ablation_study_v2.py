"""Verify the completed development experiment without scoring historical test."""
from pathlib import Path
import copy
import json
import sys

import nbformat
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai"))
from src.models import ablation_study_v2 as a
from src.models import shared_stress_study as v1
from src.models.stable_threshold import select_threshold


def assert_same_metrics(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key in expected:
            assert_same_metrics(actual[key], expected[key])
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for first, second in zip(actual, expected, strict=True):
            assert_same_metrics(first, second)
    elif isinstance(expected, float):
        # Parallel tree reductions may differ at machine epsilon; counts/classes remain exact.
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)
    else:
        assert actual == expected


def audit():
    lock = a.verify_selection()
    X, y, rows = a.load_development("train")
    VX, vy, vrows = a.load_development("validation")
    # No test partition is loaded. Check development people/session components independently.
    combined = rows + vrows
    components = v1.group_ids(combined)
    assert not set(components[:len(rows)]) & set(components[len(rows):])
    groups = v1.group_ids(rows)
    folds = a.fold_indices()
    assigned = np.zeros(len(rows), dtype=int)
    for training, held in folds:
        assert not set(groups[training]) & set(groups[held])
        assert not set(training) & set(held)
        assert set(training) | set(held) == set(range(len(rows)))
        assigned[held] += 1
    assert np.all(assigned == 1)
    config_count = finalist_count = 0
    all_results = []
    for subset, configuration in a.feature_sets().items():
        for spec in v1.specifications():
            folder = a.RUN / "cv" / subset / spec["name"]
            result = v1.read_json(folder / "result.json")
            probability = np.load(folder / "oof.npy", allow_pickle=False)
            assert probability.shape == y.shape and np.isfinite(probability).all()
            assert result["spec"] == spec and result["selected_feature_names"] == configuration["feature_names"]
            grid = [.5] if spec["family"] == "dummy" else a.frozen_protocol()["threshold_grid"]
            threshold, score = select_threshold(y, probability, rows, grid)
            assert threshold == result["threshold_raw"] and score == result["exact_score"]
            for saved, (training, held) in zip(result["fold_reports"], folds, strict=True):
                assert saved["train_groups"] == sorted(set(groups[training]))
                assert saved["held_groups"] == sorted(set(groups[held]))
                assert saved["train_rows"] == saved["preprocessing_fit_rows"] == len(training)
                assert saved["held_rows"] == len(held) and not saved["held_used_for_fit"]
            assert not result["validation_used_in_fit"] and not result["historical_test_loaded"]
            config_count += 1
        for winner in a.family_winners(subset):
            name = winner["spec"]["name"]
            result = v1.read_json(a.RUN / "finalists" / subset / name / "validation.json")
            bundle = a.load_bundle(subset, name)
            assert result["feature_names"] == bundle["feature_names"] == configuration["feature_names"]
            assert bundle["spec"] == winner["spec"] and bundle["base_feature_names"] == list(v1.FEATURES)
            assert result["fit_rows"] == len(X) and result["fit_partition"] == "train"
            probability = a.predict_bundle(bundle, VX)
            recorded = np.load(a.RUN / "finalists" / subset / name / "validation_prob.npy", allow_pickle=False)
            np.testing.assert_allclose(probability, recorded, rtol=0, atol=1e-12)
            computed = v1.grouped_metrics(vy, probability, vrows, bundle["threshold"])
            assert_same_metrics(computed, result["validation_report"])
            np.testing.assert_array_equal(probability >= bundle['threshold'], recorded >= bundle['threshold'])
            _, exact = select_threshold(vy, probability, vrows, [bundle["threshold"]])
            assert exact == result["validation_exact_score"]
            # Preprocessing constants must come from train, not validation or the full dataset.
            pipe = bundle["pipeline"]
            np.testing.assert_allclose(pipe.named_steps["imputer"].statistics_,
                np.nanmedian(X[:, configuration["indices"]], axis=0), rtol=0, atol=1e-12)
            if winner["spec"]["family"] == "logistic":
                imputed_train = pipe.named_steps["imputer"].transform(X[:, configuration["indices"]])
                np.testing.assert_allclose(pipe.named_steps["scaler"].mean_, imputed_train.mean(axis=0), rtol=0, atol=1e-12)
            mutated = VX.copy()
            for column in configuration["excluded"]:
                mutated[:, list(v1.FEATURES).index(column)] = 123456
            deterministic = copy.deepcopy(bundle)
            if 'n_jobs' in deterministic['pipeline'].named_steps['model'].get_params():
                deterministic['pipeline'].named_steps['model'].set_params(n_jobs=1)
            np.testing.assert_array_equal(a.predict_bundle(deterministic, mutated),
                a.predict_bundle(deterministic, VX))
            assert not result["test_loaded"] and not result["validation_used_for_fit"]
            all_results.append(result)
            finalist_count += 1
    # Recompute the decision in the frozen enumeration order, using exact-count ranking.
    def key(result):
        return (*a.exact_rank(result["validation_exact_score"]),
                -result["validation_report"]["overall"]["log_loss"],
                -result["cost"]["estimated_readonly_table_bytes"])
    chosen = max((r for r in all_results if r["spec"]["family"] != "dummy"), key=key)
    assert (chosen["feature_set"], chosen["spec"]["name"], chosen["threshold"]) == (
        lock["selected_feature_set"], lock["selected_model"], lock["threshold"])
    old_hashes = v1.read_json(v1.RUN / "diagnostics-v1/diagnosis.json")["protected_hashes_before"]
    assert all(v1.sha(Path(path).read_bytes()) == digest for path, digest in old_hashes.items())
    notebook = nbformat.read(ROOT / "ai/notebooks/12-development-feature-ablation.ipynb", as_version=4)
    nbformat.validate(notebook)
    code_cells = [c for c in notebook.cells if c.cell_type == "code"]
    assert notebook.metadata["asd_execution"]["complete"]
    assert [c.execution_count for c in code_cells] == list(range(1, len(code_cells) + 1))
    assert all(c.outputs and not any(o.output_type == "error" for o in c.outputs) for c in code_cells)
    prior_notebooks = v1.read_json(v1.RUN / "audit.json")["notebooks"]
    for name, evidence in prior_notebooks.items():
        assert v1.sha((ROOT / "ai/notebooks" / name).read_bytes()) == evidence["sha256"]
    total_cells = len(code_cells) + sum(e["executed_cells"] for e in prior_notebooks.values())
    result = {"status": "PASS", "cv_configurations": config_count, "validation_finalists": finalist_count,
        "executed_code_cells": len(code_cells), "development_rows": [len(X), len(VX)],
        "prior_notebooks_unchanged": len(prior_notebooks), "total_07_to_12_executed_code_cells": total_cells,
        "feature_counts": [f["count"] for f in a.feature_sets().values()],
        "shared_folds": len(folds), "development_group_overlap": 0,
        "oof_prediction_count_per_row": 1, "threshold_ranking_exact_rechecked": True,
        "train_only_imputer_scaler_rechecked": True, "excluded_columns_invariance_rechecked": True,
        "frozen_evidence_files": len(lock["evidence_sha256"]), "v1_protected_files_unchanged": len(old_hashes),
        "old_test_scored": False, "production_changed": False,
        "interpretation": "Integrity audit only, not proof of accuracy on new people"}
    v1.write_json(a.RUN / "validation-audit.json", result)
    return result


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
