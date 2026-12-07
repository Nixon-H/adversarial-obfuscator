"""LA-1606 regression pins: self-check test-audit tests must be evidentiary.

The original coverage asserted only nonnegative scores.  These pins inspect
the live AST of the replacement tests for concrete inputs and assertions,
then independently exercise the failing/passing execution-probe contract in
an isolated synthetic test tree.
"""

import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SELF_CHECK_TEST = os.path.join(ROOT, "tests", "test_self_check.py")


def _method_node(method_name: str) -> ast.FunctionDef:
    tree = ast.parse(open(SELF_CHECK_TEST, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "TestSelfCheckerTests":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return item
    raise AssertionError(f"TestSelfCheckerTests.{method_name} not found")


def _call_names(fn: ast.FunctionDef) -> set[str]:
    names = set()
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            names.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            base = node.func.value
            if isinstance(base, ast.Name):
                names.add(f"{base.id}.{node.func.attr}")
            names.add(node.func.attr)
    return names


def _isolated_scanner(monkeypatch, tmp_path):
    import importlib
    checker_mod = importlib.import_module("scripts.self_check.checker")
    monkeypatch.setattr(checker_mod, "_ROOT", str(tmp_path))
    # Standalone simulation: the production guard correctly skips nested
    # probes inside a real pytest run; these tests exercise the standalone
    # probe path itself, so the pytest-run marker must not apply.
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    return tests_dir


def test_absent_test_dir_test_asserts_the_critical_absence_branch():
    fn = _method_node("test_check_tests_no_tests_dir")
    calls = _call_names(fn)
    assert "scan_tests" in calls
    assert "setattr" in calls
    assert any(
        isinstance(node, ast.Constant) and node.value == "Tests directory missing"
        for node in ast.walk(fn)
    )


def test_count_test_reads_synthetic_files_and_asserts_metrics():
    fn = _method_node("test_check_tests_counts_files_functions_and_benchmarks")
    calls = _call_names(fn)
    assert "write_text" in calls
    assert "scan_tests" in calls
    constants = {
        node.value for node in ast.walk(fn)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "test_file_count" in constants
    assert "bench_file_count" in constants
    assert "test_function_count" in constants


def test_execution_tests_materialize_pass_fail_and_malformed_files():
    expectations = {
        "test_check_tests_detects_failing_execution_probe": "test_failures",
        "test_check_tests_passing_probe_is_positive_control": "test_failures",
        "test_check_tests_malformed_file_is_collection_failure": "collection_integrity",
    }
    for method, metric in expectations.items():
        fn = _method_node(method)
        calls = _call_names(fn)
        assert "write_text" in calls, method
        assert "scan_tests" in calls, method
        constants = {
            node.value for node in ast.walk(fn)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        assert metric in constants, method


def test_failing_probe_is_detected_in_isolated_tree(monkeypatch, tmp_path):
    from scripts.self_check.checker import SelfChecker

    tests_dir = _isolated_scanner(monkeypatch, tmp_path)
    (tests_dir / "test_linefix_failure.py").write_text(
        "def test_failure():\n    assert False\n")
    cat = SelfChecker().scan_tests()
    assert cat.execution_evidence["failed"] >= 1
    assert any(f.metric_name == "test_failures" for f in cat.findings)


def test_passing_probe_remains_positive_control(monkeypatch, tmp_path):
    from scripts.self_check.checker import SelfChecker

    tests_dir = _isolated_scanner(monkeypatch, tmp_path)
    (tests_dir / "test_linefix_passing.py").write_text(
        "def test_passing():\n    assert True\n")
    cat = SelfChecker().scan_tests()
    assert cat.execution_evidence["failed"] == 0
    assert cat.execution_evidence["passed"] >= 1
    assert not any(f.metric_name == "test_failures" for f in cat.findings)
