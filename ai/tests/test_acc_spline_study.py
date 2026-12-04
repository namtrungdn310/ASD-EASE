"""Focused isolation/leakage/selection checks for the offline spline study."""
from copy import deepcopy
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.models import acc_spline_study as experiment


def inputs():
    X = np.random.default_rng(19).normal(size=(48, 32))
    X[:9, 25] = np.nan
    X[:, 31] = np.nan
    X[:, 14] = 9.81  # A training-constant ACC column must remain usable.
    return X


def test_acc_extrapolation_is_bounded_without_raw_acc_bypass():
    X = inputs()
    pipe = experiment.estimator({'knots': 3, 'C': .3}, 17)
    pipe.fit(X, np.arange(len(X)) % 2)
    probe = np.tile(np.r_[np.nanmedian(X[:, :31], axis=0), np.nan], (2, 1))
    probe[0, 14:23] = np.nanmax(X[:, 14:23], axis=0) + 10
    probe[1, 14:23] = probe[0, 14:23] + 1_000_000
    np.testing.assert_allclose(pipe.predict_proba(probe)[0], pipe.predict_proba(probe)[1], atol=1e-12)
    transformed = pipe.named_steps['basis'].transform(pipe.named_steps['imputer'].transform(probe))
    # Nine ACC columns each produce three non-bias bases; 23 other columns
    # and two learned missing flags are passed through, with no raw ACC copy.
    assert transformed.shape[1] == 9 * 3 + 23 + 2


def test_held_data_cannot_change_training_knots_or_imputer():
    X = inputs()
    before = X.copy()
    pipe = experiment.estimator({'knots': 5, 'C': .3}, 17)
    pipe.fit(X, np.arange(len(X)) % 2)
    spline = pipe.named_steps['basis'].named_transformers_['acc']
    knots = [s.t.copy() for s in spline.bsplines_]
    medians = pipe.named_steps['imputer'].statistics_.copy()
    assert np.isfinite(pipe.predict_proba(np.full((2, 32), 1e6))).all()
    for old, now in zip(knots, spline.bsplines_):
        np.testing.assert_array_equal(old, now.t)
    np.testing.assert_array_equal(medians, pipe.named_steps['imputer'].statistics_)
    np.testing.assert_array_equal(X, before)


def test_hr_and_gsr_are_unchanged_in_linear_remainder_and_missing_is_explicit():
    X = inputs()
    pipe = experiment.estimator({'knots': 3, 'C': .3}, 17)
    pipe.fit(X, np.arange(len(X)) % 2)
    imputed = pipe.named_steps['imputer'].transform(X)
    transformed = pipe.named_steps['basis'].transform(imputed)
    keep = list(range(14)) + list(range(23, imputed.shape[1]))
    np.testing.assert_array_equal(transformed[:, 27:], imputed[:, keep])
    assert pipe.named_steps['imputer'].indicator_.features_.tolist() == [25, 31]


def test_selection_never_prefers_lower_saturation_over_ascent_guard():
    def candidate(sat, failure):
        return {'spec': {'name': str(sat)}, 'assessment': {
            'quality_failures': failure, 'device_negative_saturation': {'spline': sat},
            'device_brier': {'spline': .1},
            'spline': {'cohort_equal_participant_balanced_accuracy': .8}}}
    good = candidate(20, [])
    bad = candidate(0, ['legacy/trigger_0.9'])
    chosen, eligible = experiment.choose([bad, good])
    assert eligible and chosen is good


def test_no_eligible_candidate_is_reported_explicitly():
    candidate = {'rank': {'cohort_person_ba_exact': '4/5', 'stress_f2_exact': '4/5',
        'macro_f1_exact': '4/5'}, 'assessment': {'quality_failures': ['onset_0.9'],
        'spline': {'overall': {'brier': .1}}}}
    chosen, eligible = experiment.choose([candidate])
    assert chosen is candidate and not eligible


def test_onset_replay_never_bridges_a_gap_or_new_segment():
    rows = [dict(source='DEVICE', subject_id='TEST', recording_id='r', segment_id='a',
        window_end_ms=t) for t in (60000, 70000, 90000)]
    within = experiment.onset_comparison(rows, np.ones(3), [.95, .95, .1], [.1, .95, .95], .9)
    assert within['retention'] == 1
    changed = deepcopy(rows)
    changed[1]['segment_id'] = 'b'
    separated = experiment.onset_comparison(changed, np.ones(3), [.95, .1, .1], [.1, .95, .95], .9)
    assert separated['retention'] == 0


def test_quality_check_catches_lost_90_percent_trigger_even_with_equal_accuracy():
    y = np.array([0, 1] * 60)
    rows = [dict(source='DEVICE', cohort='legacy', subject_id=f'T{i // 10}',
        subject_group=f'T{i // 10}', recording_id=f'r{i // 10}', segment_id='a',
        window_end_ms=60000 + (i % 10) * 10000) for i in range(len(y))]
    baseline = np.where(y, .95, .05)
    candidate = np.where(y, .85, .05)
    result = experiment.assess(y, rows, baseline, candidate, .5, .5)
    assert result['baseline']['overall']['accuracy'] == result['spline']['overall']['accuracy']
    assert 'legacy/trigger_0.9' in result['quality_failures']
