"""Synthetic-only checks of causality and proposal bookkeeping, not ML quality."""
from copy import deepcopy
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.models.recovery_window_study import recovery_signals, tail_features


def observations():
    return [{'end_ms': i * 1000, 'gsr_change': .25, 'hr': 80., 'ax': 0., 'ay': 0., 'az': 9.81}
            for i in range(1, 62)]


def metadata(ends, segment='one'):
    return [dict(source='DEVICE', subject_id='TEST', recording_id='r', segment_id=segment,
                 window_end_ms=end) for end in ends]


def test_tail_is_causal_and_keeps_the_existing_gsr_baseline():
    rows = observations()
    rows[-1].update(hr=240, gsr_change=9.)  # Future relative to the requested window.
    before = deepcopy(rows)
    result = tail_features(rows, 0, 60000)
    assert result[0] == .25
    assert result[23] == 20
    assert result[24] == 1
    assert result[25] == 80
    assert rows == before


def test_short_support_and_unrepresented_gaps_are_not_complete_windows():
    assert tail_features(observations(), 50000, 60000) is None
    rows = observations()
    rows = [r for r in rows if r['end_ms'] != 45000]
    assert tail_features(rows, 0, 60000) is None


def test_missing_hr_is_missing_not_a_held_or_imputed_observation():
    rows = observations()
    for row in rows:
        if row['end_ms'] > 40000:
            row['hr'] = None
    result = tail_features(rows, 0, 60000)
    assert result[23] == result[24] == 0
    assert np.isnan(result[25])


def test_recovery_waits_for_two_auxiliary_results_and_never_edits_main_scores():
    main = np.array([.95, .99, .99])
    before = main.copy()
    high, signal, _ = recovery_signals(metadata([60000, 70000, 80000]), main, [.8, .65, .65])
    assert high.tolist() == [True, True, True]
    assert signal.tolist() == [False, False, True]
    np.testing.assert_array_equal(main, before)


def test_gap_missing_result_or_segment_change_cannot_confirm_recovery():
    for rows, aux in [
        (metadata([60000, 80000]), [.1, .1]),
        (metadata([60000, 70000, 80000]), [.1, np.nan, .1]),
        (metadata([60000]) + metadata([70000], 'two'), [.1, .1]),
    ]:
        _, signal, _ = recovery_signals(rows, np.full(len(rows), .99), aux)
        assert not signal.any()


def test_helper_does_not_create_high_states_or_carry_a_previous_high_episode():
    high, signal, _ = recovery_signals(metadata([60000, 70000, 80000, 90000]),
        [.95, .60, .82, .95], [.1, .1, .1, .1])
    assert high.tolist() == [True, False, False, True]
    assert not signal.any()
