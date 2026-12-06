"""LA-902: artefact-gate property failures are not swallowed.

Every exception except NameError was discarded as a possible
wrong-candidate TypeError -- AssertionError, semantic regressions,
and runtime exceptions all passed the gate.  TypeError alone is the
legitimate shape-mismatch case; everything else fails.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_assertionerror_fails_gate():
    src = open(ROOT + "/scripts/transfer/artefact_gate.py", encoding="utf-8").read()
    idx = src.index("except TypeError")
    segment = src[idx:idx + 900]
    assert "except Exception as exc" in segment and "fails.append" in segment, \
        "non-TypeError property failures must fail the gate -- LA-902"


def test_swallow_comment_removed():
    src = open(ROOT + "/scripts/transfer/artefact_gate.py", encoding="utf-8").read()
    assert "only NameError and import-time failures are defects" not in src, \
        "that comment documented the swallow-everything semantics"


def test_typeerror_remains_nonapplicable():
    """TypeError is the legitimate shape-mismatch non-evidence case."""
    src = open(ROOT + "/scripts/transfer/artefact_gate.py", encoding="utf-8").read()
    assert "except TypeError" in src


def test_positive_control_semantic_failure_discriminated():
    """AssertionError and TypeError are genuinely different evidence."""
    def fn():
        return 42
    try:
        assert fn() == 0, "regression"
        raise SystemExit("control error")
    except AssertionError:
        pass
    try:
        fn(1, 2)
        raise SystemExit("control error 2")
    except TypeError:
        pass
