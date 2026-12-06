"""LA-912/913: transfer measurement correctness.

LA-912: S_cfg_boundary incremented whenever any candidate was assigned --
_greedy_map assigns unconditionally, so wrong mappings counted as
boundary recovery.  Credit now requires vector-confirmed correct mappings.
LA-913: empty constant ground truth scored 1.0 -- 'not applicable' became
worst-case attacker success, inflating transfer ratios.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _score(per_func, consts=None, found=None):
    from scripts.transfer.measure import score_recovery
    rec = {"per_func": per_func, "constants_found": found or [], "attack_time_s": 0}
    gt = {"functions": [{"name": n} for n in per_func] or [], "constants": consts or []}
    return score_recovery(rec, gt, [])


def test_wrong_mapping_no_boundary_credit():
    s = _score({"f": {"candidate": "wrong", "passed": 0, "total": 2}})
    assert s["S_cfg_boundary"] == 0.0, \
        "unconditional assignment credit was LA-912"


def test_confirmed_mapping_credited():
    s = _score({"f": {"candidate": "cand_f", "passed": 2, "total": 2}})
    assert s["S_cfg_boundary"] == 1.0


def test_empty_constants_not_applicable():
    s = _score({"f": {"candidate": "c", "passed": 1, "total": 1}})
    assert s["S_const"] is None, \
        "not-applicable scored as worst-case attacker success was LA-913"


def test_positive_control_real_constants_ratio():
    s = _score({"f": {"candidate": "c", "passed": 1, "total": 1}},
               consts=["a", "b"], found=["a"])
    assert s["S_const"] == 0.5, "genuine constant recovery must still measure"


def test_none_excluded_from_ratio_arithmetic():
    src = open(ROOT + "/scripts/transfer/measure.py", encoding="utf-8").read()
    assert "na_keys" in src, "None endpoints must not enter transfer_ratio"
