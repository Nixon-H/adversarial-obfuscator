"""LA-954/956 regression pins: forced-equality honesty + per-family aggregates."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.transfer.matched_external import PAIRINGS, aggregate, classify_cp


def test_la954_negative_cp_invalid_not_forced():
    assert classify_cp(-1) == "invalid-negative-residual"
    assert classify_cp(-100) == "invalid-negative-residual"


def test_la954_zero_and_positive_unchanged():
    assert classify_cp(0) == "forced"
    assert classify_cp(5) == "load-bearing"


def test_la956_per_family_aggregates():
    keys = {label: 1.0 for label, _, _ in PAIRINGS}
    rows = [
        {"group": "blind", "before": dict(keys), "after": dict(keys),
         "c": {"A": 0, "B": 2, "C": 0}, "cp": {"A": 0, "B": 1, "C": -1}},
        {"group": "blind", "before": dict(keys), "after": dict(keys),
         "c": {"A": 1, "B": 0, "C": 0}, "cp": {"A": 0, "B": 0, "C": 0}},
    ]
    agg = aggregate(rows)
    pf = agg["blind"]["per_family"]
    assert "B" in pf and "C" in pf
    assert pf["B"]["load_bearing_cp"] == 1
    assert pf["C"]["invalid_cp"] == 1
    assert agg["blind"]["forced_cp"] == 2  # family-A compat key


def test_la956_invalid_cp_never_forced():
    keys = {label: 1.0 for label, _, _ in PAIRINGS}
    rows = [{"group": "blind", "before": dict(keys), "after": dict(keys),
             "c": {"A": 0}, "cp": {"A": -3}}]
    agg = aggregate(rows)
    pf = agg["blind"]["per_family"]
    assert pf["A"]["forced_cp"] == 0
    assert pf["A"]["invalid_cp"] == 1
