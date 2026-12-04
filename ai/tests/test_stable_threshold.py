from fractions import Fraction
import numpy as np
import pytest
from src.models.stable_threshold import select_threshold


def fixture():
    y=np.tile([0,1],55)
    prob=np.random.default_rng(92).uniform(size=len(y))
    rows=[{'subject_group':'P'+str(i//10),'cohort':'fixture'} for i in range(len(y))]
    return y,prob,rows


def test_exact_tie_uses_f2_and_is_invariant_to_person_and_row_order():
    y,prob,rows=fixture()
    threshold,report=select_threshold(y,prob,rows,np.arange(.1,.901,.02).round(3))
    assert threshold==.82
    assert Fraction(report['cohort_person_ba_exact'])==Fraction(59,110)
    rng=np.random.default_rng(847)
    for _ in range(12):
        indices=rng.permutation(len(y))
        again,other=select_threshold(y[indices],prob[indices],[rows[i] for i in indices],np.arange(.1,.901,.02).round(3)[::-1])
        assert (again,other)==(threshold,report)


def test_final_equal_distance_tie_prefers_lower_threshold():
    y=np.array([0,1]);prob=np.array([.1,.9])
    rows=[{'subject_group':'P','cohort':'fixture'}]*2
    assert select_threshold(y,prob,rows,[.6,.4])[0]==.4


def test_invalid_probabilities_cannot_enter_selection():
    y,prob,rows=fixture();prob[0]=np.nan
    with pytest.raises(ValueError,match='finite'):select_threshold(y,prob,rows,[.5])
