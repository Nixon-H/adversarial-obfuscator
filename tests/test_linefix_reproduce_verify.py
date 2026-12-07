"""LA-940/941 regression pins: automated verification + error taxonomy."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.reproduce import _score, verify_rows


def test_la940_numeric_verdicts():
    rows = [("m1", {"cells": 51}, None, "51 cells"),
            ("m2", {"probes": 5.0}, None, "mean 8.3 probes")]
    v = verify_rows(rows)
    assert [x["verdict"] for x in v] == ["match", "drift"]
    assert v[1]["unmatched"] == [8.3]


def test_la940_unverifiable_when_no_numbers():
    rows = [("m", " qualitative result ", None, "qualitative claim")]
    v = verify_rows(rows)
    assert v[0]["verdict"] == "unverifiable"


def test_la941_artifact_invalid_taxonomy():
    errs = []
    res = _score("def broken(:\n    x", [lambda f: True], errs)
    assert res == []
    assert any(e["kind"] == "artifact_invalid" for e in errs)


def test_la941_property_error_taxonomy():
    def boom(fn):
        raise RuntimeError("boom")
    errs = []
    _score("def f(x):\n    return x\n", [boom], errs)
    assert any(e["kind"] == "property_error" for e in errs)


def test_la941_clean_passing_unaffected():
    errs = []
    res = _score("def f(x):\n    return x\n", [lambda f: f(1) == 1], errs)
    assert res == ["f"]
    assert not errs
