"""LA-623/624 regression pins: silent-fallback and scoring honesty."""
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


def test_la623_reraise_not_silent():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"reraise.py": "def f():\n    try:\n        risky()\n    except Exception:\n        raise\n"})
        r = em.SecurityInvariantEngine(root)._check_no_silent_fallback()
        assert not any("reraise.py" in v.file_path for v in r.violations)


def test_la623_pass_handler_flagged():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"silent.py": "def g():\n    try:\n        risky()\n    except Exception:\n        pass\n"})
        r = em.SecurityInvariantEngine(root)._check_no_silent_fallback()
        assert any("silent.py" in v.file_path for v in r.violations)


def test_la623_coverage_counts_inspected_blocks():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"two.py": "def g():\n    try:\n        a()\n    except Exception:\n        pass\n    try:\n        b()\n    except Exception:\n        raise\n"})
        r = em.SecurityInvariantEngine(root)._check_no_silent_fallback()
        assert r.checks_performed >= 2, "coverage counts inspected handlers, not violations"
        assert len(r.violations) == 1


def test_la624_private_functions_out_of_scope():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"docs.py": "def _private():\n    pass\n"})
        r = em.SecurityInvariantEngine(root)._check_no_undocumented_assumptions()
        assert not r.violations


def test_la624_undocumented_public_low_not_dominant():
    with tempfile.TemporaryDirectory() as root:
        _mk(root, {"docs.py": "def public_api():\n    pass\n"})
        r = em.SecurityInvariantEngine(root)._check_no_undocumented_assumptions()
        assert any(v.severity == "LOW" for v in r.violations)


def test_la624_scoring_is_severity_weighted():
    src = open("scripts/invariant_engine/engine.py").read()
    assert "SEVERITY_WEIGHTS" in src
    assert "total_violations * 5" not in src
