"""LA-908 regression pins: distance-thresholded recovery mapping."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.attack import _greedy_map, unmapped_functions

_W = {"stmts": 1.0, "struct": 0.5, "shape": 1.0, "var": 1.0}


def _feats(stmts, loops=0):
    return {"arity": 2, "has_var": False, "n_stmts": stmts, "hist": {},
            "n_loops": loops, "n_try": 0, "n_str": 0}


def test_la908_close_match_maps():
    gt = {"orig": _feats(5)}
    m = _greedy_map({"fn_a": _feats(5), "fn_b": _feats(30)}, gt, _W)
    assert m.get("orig") == "fn_a"


def test_la908_distant_not_mapped():
    gt = {"orig": _feats(5)}
    m = _greedy_map({"fn_far": _feats(30)}, gt, _W)
    assert "orig" not in m


def test_la908_unmapped_surfaced():
    gt = {"orig": _feats(5)}
    u = unmapped_functions({"fn_far": _feats(30)}, gt, _W)
    assert "orig" in u
    assert u["orig"]["reason"] == "exceeds_max_map_distance"


def test_la908_arity_mismatch_never_maps():
    gt = {"orig": _feats(5)}
    far = dict(_feats(5), arity=3)
    m = _greedy_map({"fn_x": far}, gt, _W)
    assert "orig" not in m
