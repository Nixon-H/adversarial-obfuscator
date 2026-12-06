"""LA-1608 regression pins: round-2 error-path tests must be behavioral.

The cited regressions used to pass by finding strings in source.  These
pins check the live AST of those tests for the behavioral operations that
make them meaningful, and directly exercise the attestation evidence gate
in both rejection and acceptance directions.
"""

import ast
import json
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ROUND2 = os.path.join(ROOT, "tests", "test_round2_defect_regression.py")


def _method_node(class_name: str, method_name: str) -> ast.FunctionDef:
    tree = ast.parse(open(ROUND2, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return item
    raise AssertionError(f"{class_name}.{method_name} not found")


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


def test_fhe_memory_error_test_constructs_the_untracked_load():
    fn = _method_node("TestFHEMemoryModel", "test_untracked_memory_load_raises")
    calls = _call_names(fn)
    assert "IrFunction" in calls
    assert "alloca" in calls
    assert "load" in calls
    assert "is_fhe_compatible" in calls
    assert "pytest.raises" in calls
    assert "convert_function" in calls


def test_miscompile_test_runs_stage_and_reads_emitted_manifest():
    fn = _method_node("TestFHEHonestReporting", "test_miscompiled_status_exists")
    calls = _call_names(fn)
    assert "compile_py_to_ir" in calls
    assert "stage_fhe_vm" in calls
    assert "json.loads" in calls
    assert "read_text" in calls


def test_synthesis_test_applies_a_config_and_checks_live_namespace():
    fn = _method_node(
        "TestSynthesisRepairs", "test_phantom_flags_not_written_to_live_config")
    calls = _call_names(fn)
    assert "ProtectionPlan" in calls
    assert "stage_synthesis" in calls
    assert "hasattr" in calls
    assert "json.loads" in calls


def test_attestation_test_invokes_the_real_attestation_path():
    fn = _method_node(
        "TestAttestationExecution", "test_attestation_validates_executed_count")
    calls = _call_names(fn)
    assert "run_sw_attestation_tests" in calls
    assert "json.loads" in calls


def test_attestation_gate_rejects_zero_executed_tests(monkeypatch, tmp_path):
    import scripts.build as build

    def fake_cargo(*args, **kwargs):
        return types.SimpleNamespace(
            returncode=0,
            stdout="test result: ok. 0 passed; 0 failed; 0 ignored\n",
            stderr="",
        )

    monkeypatch.setattr(build.subprocess, "run", fake_cargo)
    result = build.run_sw_attestation_tests(build_dir=str(tmp_path))
    assert result["success"] is False
    assert result["tests_executed"] == 0
    assert not (tmp_path / "attestation_result.json").exists()


def test_attestation_gate_rejects_failing_cargo_even_with_passes(monkeypatch, tmp_path):
    import scripts.build as build

    def fake_cargo(*args, **kwargs):
        return types.SimpleNamespace(
            returncode=101,
            stdout="test result: FAILED. 2 passed; 1 failed; 0 ignored\n",
            stderr="failure",
        )

    monkeypatch.setattr(build.subprocess, "run", fake_cargo)
    result = build.run_sw_attestation_tests(build_dir=str(tmp_path))
    assert result["success"] is False
    assert result["tests_executed"] == 2
    assert not (tmp_path / "attestation_result.json").exists()


def test_attestation_gate_accepts_real_green_execution(monkeypatch, tmp_path):
    import scripts.build as build

    def fake_cargo(*args, **kwargs):
        return types.SimpleNamespace(
            returncode=0,
            stdout="test result: ok. 2 passed; 0 failed; 0 ignored\n",
            stderr="",
        )

    monkeypatch.setattr(build.subprocess, "run", fake_cargo)
    result = build.run_sw_attestation_tests(build_dir=str(tmp_path))
    assert result["success"] is True
    artifact = json.loads((tmp_path / "attestation_result.json").read_text())
    assert artifact["tests_executed"] == 2
    assert artifact["returncode"] == 0
