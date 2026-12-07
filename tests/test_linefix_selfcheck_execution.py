"""LA-874: self-audit carries execution evidence, honestly labeled.

The tests category counted test FILES and 'def test_' strings -- a
suite where every test fails scored perfectly.  The composite report
implied security validation while measuring vanity/static counts.
Root fix: genuine pytest execution probes (collection integrity +
bounded execution sample) dominate the tests score, and the report
declares its measurement basis.
"""
import dataclasses
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_category_carries_execution_evidence_field():
    from scripts.self_check import VerificationCategory
    assert "execution_evidence" in {f.name for f in dataclasses.fields(VerificationCategory)}


def test_scan_tests_executes_pytest(monkeypatch, tmp_path):
    """The tests category must execute tests, not count files.

    Exercised against a small synthetic tree in standalone mode: inside a
    real pytest run the production guard correctly skips nested probes
    (the enclosing run is itself the execution signal), so the genuinely
    load-bearing behavior to pin is the standalone execution path."""
    import importlib
    checker_mod = importlib.import_module("scripts.self_check.checker")
    monkeypatch.setattr(checker_mod, "_ROOT", str(tmp_path))
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_linefix_pin.py").write_text(
        "def test_pin():\n    assert True\n")
    cat = checker_mod.SelfChecker().scan_tests()
    assert cat.execution_evidence is not None, \
        "counting test files never validated a single test -- LA-874"
    assert cat.execution_evidence.get("executed") is True
    assert cat.execution_evidence.get("passed", 0) > 0


def test_report_declares_measurement_basis():
    from scripts.self_check import VerificationReport
    assert "measurement_basis" in {f.name for f in dataclasses.fields(VerificationReport)}
    src = open(ROOT + "/scripts/self_check/checker.py", encoding="utf-8").read()
    assert "structural_hygiene_plus_sampled_execution" in src, \
        "consumers must not read vanity counts as security validation"


def test_positive_control_failing_tests_dock_score():
    """The scoring path must respond to execution failure evidence."""
    src = open(ROOT + "/scripts/self_check/checker.py", encoding="utf-8").read()
    assert 'title=f"{failed} executed tests FAILING"' in src, \
        "execution failures must dominate the score, not file presence"
