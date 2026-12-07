"""LA-950 regression pins: full-vocabulary VM extraction."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.vm_dispatch import virtualize_source
from scripts.transfer import vm_attack as V

TOY = ("def f(n):\n    a = 0\n    for i in range(n):\n"
       "        a = a + i\n    return a\n")
EXC = ("def g(xs):\n    out = []\n    for x in xs:\n"
       "        try:\n            out.append(10 / x)\n"
       "        except ZeroDivisionError:\n            out.append(None)\n"
       "    return out\n")


def test_la950_zero_unmatched_both_families():
    for fam in ("a", "b"):
        code, stats = virtualize_source(TOY, seed=11, family=fam)
        ext = V.extract(code)
        assert ext["ok"]
        assert ext["unmatched_total"] == 0, (fam, ext["unmatched_total"])
        assert ext["partial_map"] is False


def test_la950_zero_unmatched_exception_flow():
    for fam in ("a", "b"):
        code, stats = virtualize_source(EXC, seed=22, family=fam)
        if stats.get("virtualized", 0) < 1:
            continue
        ext = V.extract(code)
        assert ext["unmatched_total"] == 0


def test_la950_op_space_complete():
    from obfuscator.vm_dispatch import OPS as EMITTER_OPS
    missing = set(EMITTER_OPS) - set(V.OPS)
    assert not missing, missing


def test_la950_self_decode_honest_ok():
    code, _ = virtualize_source(TOY, seed=33, family="b")
    s, npos, ntot, status = V.self_score(code)
    assert s == 1.0
    assert status == "ok"


def test_la950_cross_seed_permutation_sensitivity():
    a = virtualize_source(TOY, seed=11, family="a")[0]
    b = virtualize_source(TOY, seed=22, family="a")[0]
    ea = V.extract(a)
    s, na, nt, npos = V.decode_score(b, ea)
    assert s is not None and s < 1.0


def test_la950_ambiguities_declared():
    assert "RAISE_RERAISE" in V.VM_A_SHAPE_AMBIGUITIES
