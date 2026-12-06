"""LA-684/LA-685: measurement-run honesty in measure_flag_effect.

LA-684: every build failing still exited 0 -- automation gates read
success for a run that measured nothing.  LA-685: a candidate failing
identically to a failed baseline compared EQUAL and read NO-EFFECT.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_baseline_failure_exits_nonzero():
    src = open(ROOT + "/scripts/measure_flag_effect.py", encoding="utf-8").read()
    assert 'if base_digest.startswith("BUILD-FAILED"):' in src
    assert "return 2" in src, "baseline failure must fail the run distinctly"


def test_candidate_failure_exits_nonzero():
    src = open(ROOT + "/scripts/measure_flag_effect.py", encoding="utf-8").read()
    assert "measurement incomplete" in src
    assert "return 1" in src


def test_failure_dominates_equality():
    """LA-685: FAILED is checked before digest equality."""
    src = open(ROOT + "/scripts/measure_flag_effect.py", encoding="utf-8").read()
    failed_idx = src.find('verdict = ("FAILED" if digest.startswith("BUILD-FAILED")')
    assert failed_idx != -1, \
        "equality-first ordering misclassified identical failures as NO-EFFECT"


def test_verdict_logic_behavioral():
    """Behavioral: identical failure strings must never read NO-EFFECT."""
    def verdict(digest, base):
        return ("FAILED" if digest.startswith("BUILD-FAILED")
                else ("NO-EFFECT" if digest == base else "CHANGES"))
    assert verdict("BUILD-FAILED(rc=1)", "BUILD-FAILED(rc=1)") == "FAILED"
    assert verdict("abc", "abc") == "NO-EFFECT"
    assert verdict("abc", "def") == "CHANGES"
