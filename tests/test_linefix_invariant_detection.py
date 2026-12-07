"""LA-621/622 regression pins: invariant engine detection quality."""
import os
import sys
import tempfile

sys.path.insert(0, ".")
import scripts.invariant_engine.engine as em


def _mk(root, files):
    os.makedirs(os.path.join(root, "scripts"), exist_ok=True)
    for name, body in files.items():
        with open(os.path.join(root, "scripts", name), "w") as f:
            f.write(body)


def test_la621_tautological_constant_return_flagged():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"taut.py": "def verify_signature(data):\n    return True\n"})
        r = em.SecurityInvariantEngine(root)._check_no_tautological_proof()
        assert any("taut.py" in v.file_path for v in r.violations)


def test_la621_conditional_return_not_flagged():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"legit.py": "def verify_signature(data):\n    if len(data) > 4:\n        return data[0] == 1\n    return False\n"})
        r = em.SecurityInvariantEngine(root)._check_no_tautological_proof()
        assert not any("legit.py" in v.file_path for v in r.violations)


def test_la621_constant_expr_tautology_caught():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"sneaky.py": "def validate_proof(p):\n    return bool(1)\n"})
        r = em.SecurityInvariantEngine(root)._check_no_tautological_proof()
        assert any("sneaky.py" in v.file_path for v in r.violations)


def test_la622_decimal_metric_caught():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"dec.py": "def report():\n    return {\"security_score\": 0.95}\n"})
        r = em.SecurityInvariantEngine(root)._check_no_hardcoded_metrics()
        assert any("dec.py" in v.file_path for v in r.violations)


def test_la622_kwarg_metric_caught():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"kw.py": "def build():\n    return Result(rating=87)\n"})
        r = em.SecurityInvariantEngine(root)._check_no_hardcoded_metrics()
        assert any("kw.py" in v.file_path for v in r.violations)


def test_la622_clean_file_not_flagged():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"clean.py": "def compute(x):\n    return x + 1\n"})
        r = em.SecurityInvariantEngine(root)._check_no_hardcoded_metrics()
        assert not any("clean.py" in v.file_path for v in r.violations)
