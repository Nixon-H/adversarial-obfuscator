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


def test_la910_nested_and_class_functions_are_structural_candidates():
    from scripts.transfer.attack import module_functions, structural_features
    src = (
        "def top(a):\n    return a\n"
        "class C:\n"
        "    def method(self, x):\n"
        "        def inner(y):\n"
        "            return y\n"
        "        return inner(x)\n"
        "def outer():\n"
        "    def nested(z):\n"
        "        return z\n"
        "    return nested\n"
    )
    inventory = module_functions(src)
    names = {n for n, _ in inventory}
    assert {"top", "outer", "C.method", "outer.nested", "C.method.inner"} <= names
    scoped = {n: structural_features(nd)["scope"] for n, nd in inventory}
    assert scoped["C.method"] == "class"
    assert scoped["outer.nested"] == "nested"


def test_la910_wrapper_parameter_shapes_have_finite_distance():
    from scripts.transfer.attack import _feat_distance
    original = {"arity": 3, "positional_min": 3, "positional_max": 3,
                "has_var": False, "n_stmts": 2, "hist": {}, "n_loops": 0,
                "n_try": 0, "n_str": 0, "default_count": 0, "kwonly_count": 0}
    wrapper = {"arity": 0, "positional_min": 0, "positional_max": None,
               "has_var": True, "n_stmts": 2, "hist": {}, "n_loops": 0,
               "n_try": 0, "n_str": 0, "default_count": 0, "kwonly_count": 0}
    d = _feat_distance(original, wrapper, _W)
    assert d < float("inf")
    assert d <= 1.5
    incompatible = dict(original, arity=4, positional_min=4, positional_max=4)
    assert _feat_distance(original, incompatible, _W) >= 4.0
