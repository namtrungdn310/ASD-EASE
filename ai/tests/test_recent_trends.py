"""Synthetic-only feature checks; ML quality is measured in grouped study."""
from copy import deepcopy
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.feature_extraction import shared_projection as base, recent_trends as trends
from src.models.recent_trends_study import onset_comparison


def rows():
    return [dict(end_ms=t * 1000, hr=120 if t <= 40 else 80, gsr_change=.2,
                 ax=0., ay=0., az=9.81) for t in range(1, 61)]


def test_original_features_and_inputs_are_untouched():
    data = rows()
    before = deepcopy(data)
    result = trends.extract(data, 0, 60000)
    assert len(result) == len(trends.FEATURES) == 50
    assert {k: result[k] for k in base.FEATURES} == base.extract(data, 0, 60000)
    assert data == before


def test_recent_changes_are_relative_to_earlier_part_of_same_window():
    result = trends.extract(rows(), 0, 60000)
    assert result['recent20_hr_mean_delta'] == -40
    assert result['recent10_hr_mean_delta'] == -32
    assert result['recent10_hr_slope'] == 0
    assert result['recent20_hr_observed_ratio'] == 1
    assert result['recent20_acc_norm_std_delta'] == pytest.approx(0, abs=1e-12)


def test_missing_values_remain_missing_and_reduce_observed_ratio():
    data = rows()
    for row in data[-20:]:
        row['hr'] = None
        row['az'] = None
    result = trends.extract(data, 0, 60000)
    assert result['recent20_hr_mean_delta'] is None
    assert result['recent20_hr_slope'] is None
    assert result['recent20_hr_observed_ratio'] == 0
    assert result['recent20_acc_observed_ratio'] == 0


def test_only_observations_in_declared_window_can_be_used():
    data = rows() + [dict(rows()[-1], end_ms=61000, hr=240)]
    with pytest.raises(ValueError, match='outside'):
        trends.extract(data, 0, 60000)
    result = trends.extract(rows()[-10:], 50000, 60000)
    assert result['recent10_hr_mean_delta'] is None
    assert result['recent20_hr_observed_ratio'] == .5


def test_one_recent_observation_cannot_estimate_a_slope():
    data = rows()
    for row in data[-20:]:
        row['hr'] = None
    data[-1]['hr'] = 80
    result = trends.extract(data, 0, 60000)
    assert result['recent20_hr_slope'] is None
    assert np.isclose(result['recent20_hr_observed_ratio'], .05)


def test_onset_guard_reports_loss_instead_of_hiding_it_with_better_average_scores():
    metadata = [dict(source='DEVICE', subject_id='TEST', recording_id='r', segment_id='one',
                     window_end_ms=end) for end in (60000, 70000, 80000, 90000)]
    within = onset_comparison(metadata, np.ones(4), [.95, .95, .95, .95], [.8, .92, .92, .92], .9)
    assert within['retention'] == 1
    assert within['matched_delay_seconds_median'] == 10
    late = onset_comparison(metadata, np.ones(4), [.95, .95, .95, .95], [.8, .8, .8, .95], .9)
    assert late['retention'] == 0
    assert late['matched_delay_seconds_median'] == 30


def test_onset_comparison_does_not_connect_recording_gaps():
    metadata = [dict(source='DEVICE', subject_id='TEST', recording_id='r', segment_id='one',
                     window_end_ms=end) for end in (60000, 80000)]
    result = onset_comparison(metadata, np.ones(2), [.95, .5], [.5, .95], .9)
    assert result['baseline_segments_with_onset'] == 1
    assert result['retained_within_10s'] == 0
