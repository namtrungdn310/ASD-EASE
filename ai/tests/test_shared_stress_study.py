"""Training safety tests use synthetic data, never participant exports."""
import numpy as np
import pytest

from src.models import shared_stress_study as s


def fixture():
    rng = np.random.default_rng(4321)
    X = rng.normal(size=(110, 32))
    y = np.tile([0, 1], 55)
    rows = [dict(window_id=str(i), subject_id=str(i//10), subject_group="P"+str(i//10),
        source="TEST", cohort="fixture", session_group="S"+str(i//10), recording_id="S"+str(i//10),
        segment_id="SEG", label=int(y[i]), window_start_ms=i*1000, window_end_ms=i*1000+60000) for i in range(110)]
    X[::7, 4] = np.nan
    return X, y, rows


def test_every_oof_observation_has_an_unseen_group_and_train_only_weights():
    X, y, rows = fixture()
    groups = s.group_ids(rows)
    count = np.zeros(len(y))
    for train, held in s.folds(X, y, rows):
        assert not set(groups[train]) & set(groups[held])
        count[held] += 1
        weights = s.training_weights(y[train], [rows[i] for i in train])
        assert np.isfinite(weights).all() and np.all(weights > 0)
        assert weights.mean() == pytest.approx(1)
        assert weights[y[train] == 0].sum() == pytest.approx(weights[y[train] == 1].sum())
    assert np.all(count == 1)


@pytest.mark.parametrize("family", ["dummy", "logistic", "tree", "forest", "extra", "hist", "xgboost", "catboost"])
def test_estimator_probabilities_cost_and_training_median_survive_validation_shift(family):
    if family in ("xgboost", "catboost"): pytest.importorskip(family)
    X, y, rows = fixture()
    spec = next(v for v in s.specifications() if v["family"] == family)
    pipe = s.estimator(spec)
    with s.threadpool_limits(limits=2):
        pipe.fit(X, y, **({} if family == "dummy" else {"model__sample_weight": s.training_weights(y, rows)}))
    medians = pipe.named_steps["imputer"].statistics_.copy()
    prob = s.probability(pipe, np.full_like(X[:5], 1e8))
    assert prob.shape == (5,) and np.isfinite(prob).all()
    assert np.array_equal(medians, pipe.named_steps["imputer"].statistics_)
    assert medians[4] == pytest.approx(np.nanmedian(X[:, 4]))
    cost = s.structural_cost(pipe, spec)
    assert cost["estimate_only"] and not cost["esp_runtime_measured"]
    assert cost["estimated_readonly_table_bytes"] > 0
    if family == "hist": assert not pipe.named_steps["model"].early_stopping


def test_frozen_v1_search_reaches_best_primary_score_with_float_tolerance():
    _, y, rows = fixture()
    prob = np.random.default_rng(92).uniform(size=len(y))
    chosen, report = s.choose_threshold(y, prob, rows)
    expected = max(s.protocol()["threshold_grid"], key=lambda t: (*s.rank(s.grouped_metrics(y, prob, rows, t)), -abs(t-.5)))
    # Frozen v1 sums participant means in set order; exact argmax equality was
    # an invalid invariant at roundoff ties. Preserve its historical behavior,
    # check its primary objective numerically, and test exact v2 tie rules in
    # test_stable_threshold.py. Do not claim v1's secondary tie rule is stable.
    optimum = s.grouped_metrics(y, prob, rows, expected)
    assert s.rank(report)[0] == pytest.approx(s.rank(optimum)[0], abs=1e-12)
    assert report == s.grouped_metrics(y, prob, rows, chosen)


def test_sigmoid_preserves_operating_point_and_does_not_invent_probabilities():
    y = np.tile([0, 1], 30)
    prob = .15 + .7*y + np.random.default_rng(30).uniform(-.1, .1, len(y))
    params = s.platt_fit(y, prob)
    assert params is not None and params["slope"] > 0
    threshold = .42
    calibrated_threshold = s.calibrate(np.array([threshold]), params)[0]
    assert np.array_equal(prob >= threshold, s.calibrate(prob, params) >= calibrated_threshold)
    assert s.platt_fit(y, 1-prob) is None


def test_single_class_does_not_claim_stress_recall_or_auc():
    result = s.metrics(np.zeros(8, dtype=int), np.zeros(8))
    assert result["stress_recall"] is result["stress_f1"] is result["pr_auc"] is result["roc_auc"] is None
    assert result["false_positive_rate"] == 0


def test_test_loader_requires_selection_lock_before_reading_partition(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "check_run", lambda run: {"split_path": str(tmp_path / "does-not-exist")})
    def blocked(run): raise ValueError("Test is locked")
    monkeypatch.setattr(s, "verify_lock", blocked)
    with pytest.raises(ValueError, match="locked"): s.load_partition("test", tmp_path)


def test_bootstrap_resamples_recording_components_and_reports_small_sample_limit():
    _, y, rows = fixture()
    report = s.group_bootstrap(y, .2+.6*y, rows, .5, iterations=20)
    assert report["independent_components"] == 11
    assert report["intervals"]["stress_recall"] == [1., 1.]
    assert "NOT independent-window" in report["method"]
