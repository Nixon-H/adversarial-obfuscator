"""LA-732/LA-733: oracle verdict honesty.

LA-732: finite random agreement was labeled semantic equivalence --
it is falsification-only evidence.  LA-733: exceptions collapsed to
None, so crash pairs compared equal and crashes matched legitimate
None returns.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_agreement_not_labeled_equivalence():
    from scripts.proof_soundness.oracle import TransformationOracle
    o = TransformationOracle(random_inputs=10)
    src = "def f(x):\n    return x + 1\n"
    r = o.classify_difference(src, src)
    assert r["difference_type"] == "consistent_not_proven_equivalent"
    assert "verdict_basis" in r


def test_crash_vs_value_is_difference():
    from scripts.proof_soundness.oracle import TransformationOracle
    o = TransformationOracle(random_inputs=10)
    crash = "def f(x):\n    raise ValueError('boom')\n"
    val = "def f(x):\n    return x\n"
    assert o.classify_difference(crash, val)["is_different"], \
        "crash-vs-value compared equal -- that was LA-733"


def test_identical_crash_inconclusive():
    from scripts.proof_soundness.oracle import TransformationOracle
    o = TransformationOracle(random_inputs=10)
    crash = "def f(x):\n    raise ValueError('boom')\n"
    r = o.classify_difference(crash, crash)
    assert r["difference_type"] == "inconclusive_all_errors"
    assert r["match_rate"] == 0.0, "crash agreement must not inflate the match rate"


def test_falsification_remains_sound():
    """Positive control: genuinely different code still falsifies."""
    from scripts.proof_soundness.oracle import TransformationOracle
    o = TransformationOracle(random_inputs=10)
    a = "def f(x):\n    return x + 1\n"
    b = "def f(x):\n    return x + 2\n"
    r = o.classify_difference(a, b)
    assert r["is_different"]
    assert r["divergence_count"] > 0
