"""LA-365 regression pins: confidence intervals must not understate
uncertainty for tiny samples — exact Student-t critical values and no
zero-width certainty from a single sample."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.confidence.interval import (  # noqa: E402
    _t_critical, compute_confidence_interval)


def test_exact_student_t_reference_values():
    """Reference values (95% two-tailed) the Cornish-Fisher expansion
    missed materially at small dof."""
    for dof, ref in ((1, 12.706), (2, 4.303), (5, 2.571),
                     (10, 2.228), (30, 2.042)):
        v = _t_critical(0.05, dof)
        assert abs(v - ref) < 0.01, (dof, v, ref)


def test_dof1_no_longer_972():
    """The finding witness: dof=1 must be ≈12.71, not ≈9.72."""
    v = _t_critical(0.05, 1)
    assert v > 12.0, v
    assert abs(v - 9.72) > 1.0  # the old wrong answer is excluded


def test_single_sample_unbounded_not_certain():
    ci = compute_confidence_interval([42.0])
    assert ci.distribution == "insufficient-data"
    assert ci.margin == math.inf
    assert ci.lower == -math.inf and ci.upper == math.inf
    assert not (ci.lower == ci.mean == ci.upper), (
        "zero-width certainty from one sample is fabricated precision")


def test_two_sample_interval_wider_than_normal_approx():
    """With correct t values, small-sample intervals are honestly wide."""
    ci = compute_confidence_interval([10.0, 20.0])
    assert ci.distribution == "t-distribution"
    # mean 15, sd ~7.07, se 5.0, t(0.05,1)=12.706 -> margin ~63.5
    assert ci.margin > 50.0, ci.margin


def test_large_sample_still_normal():
    ci = compute_confidence_interval([float(x) for x in range(30)])
    assert ci.distribution == "normal"
    assert math.isfinite(ci.margin)
