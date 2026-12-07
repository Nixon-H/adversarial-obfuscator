"""LA-734 regression pins: oracle subprocess isolation."""
import sys

sys.path.insert(0, ".")
from scripts.proof_soundness.oracle import TransformationOracle


def test_la734_no_inprocess_exec():
    src = open("scripts/proof_soundness/oracle.py").read()
    # execution must be subprocess-based
    assert "subprocess" in src or "_sp" in src
    # the bare in-process exec form (double-quoted, real Python code not
    # the single-quoted form inside child-runner strings) must be gone
    assert 'exec(compile(source, "<oracle>", "exec"), ns)' not in src
    assert 'eval(call_expr, ns))\n        except' not in src


def test_la734_auditor_survives_hostile_exit():
    o = TransformationOracle(random_inputs=3, seed=1)
    killer = "import sys\ndef f(x):\n    sys.exit(1)\n"
    r = o.classify_difference("def f(x):\n    return x\n", killer)
    assert isinstance(r, dict), "auditor process must survive"


def test_la734_semantics_preserved():
    o = TransformationOracle(random_inputs=5, seed=1)
    same = o.classify_difference("def f(x):\n    return x + 1\n", "def f(x):\n    return x + 1\n")
    assert same["difference_type"] == "consistent_not_proven_equivalent"
    diff = o.classify_difference("def f(x):\n    return x + 1\n", "def f(x):\n    return x + 2\n")
    assert diff["is_different"]


def test_la734_timeout_bounded():
    src = open("scripts/proof_soundness/oracle.py").read()
    assert "_SUBPROCESS_TIMEOUT_S" in src
    assert "TimeoutExpired" in src


def test_la735_exact_comparison_semantics():
    src = open("scripts/proof_soundness/oracle.py").read()
    assert "abs(o_val - m_val) > 1e-9" not in src


def test_la735_near_equal_is_divergence():
    o = TransformationOracle(random_inputs=5, seed=1)
    r = o.classify_difference("def f(x):\n    return x + 1.0\n",
                              "def f(x):\n    return x + 1.0 + 1e-10\n")
    assert r["is_different"]
