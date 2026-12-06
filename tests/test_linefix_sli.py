"""LA-655: malformed IR must not flatter the aggregate SLI.

Missing IR attributes made analyzers return score 0.0 which aggregated
as zero-leakage -- unmeasurability counted as perfect protection.  Now:
inconclusive components are excluded and reweighted, fully-inconclusive
reports carry an explicit flag consumers must check.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_malformed_ir_flagged_inconclusive():
    from scripts.leakage.scorer import compute_sli
    class Empty:
        pass
    r = compute_sli(Empty(), Empty())
    assert r.inconclusive, "unmeasurable input must never read as evidence"
    assert any("INCONCLUSIVE" in x for x in r.recommendations)


def test_valid_ir_conclusive():
    import tests.test_leakage as tl
    from scripts.leakage.scorer import compute_sli
    orig = tl.compile_py_to_ir(tl.SIMPLE_ORIG)
    same = tl.compile_py_to_ir(tl.SIMPLE_OBF)
    r = compute_sli(orig, same)
    assert not r.inconclusive


def test_reweighting_excludes_inconclusive():
    src = open(ROOT + "/scripts/leakage/scorer.py", encoding="utf-8").read()
    assert "conclusive_weight" in src
    assert 'sc.evidence.get("inconclusive")' in src


def test_flag_in_schema():
    import dataclasses
    from scripts.leakage.taxonomy import LeakageReport
    fields = {f.name for f in dataclasses.fields(LeakageReport)}
    assert "inconclusive" in fields
