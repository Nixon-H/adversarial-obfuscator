"""LA-800/802 regression pins: valid Ghidra script, enforced attack timeouts."""
import sys
import time

import pytest

sys.path.insert(0, ".")
from scripts.redteam.ghidra_runner import GHIDRA_HEADLESS_SCRIPT
from scripts.redteam.unified_attack import (
    AttackTimeoutError,
    _run_attack_with_timeout,
)


def test_la800_script_extends_ghidra_script():
    assert "extends GhidraScript" in GHIDRA_HEADLESS_SCRIPT


def test_la800_script_has_run_entrypoint():
    assert "public void run()" in GHIDRA_HEADLESS_SCRIPT


def test_la800_quality_from_output_not_interface():
    assert "decompileCompleted" in GHIDRA_HEADLESS_SCRIPT
    assert "isOpen() ?" not in GHIDRA_HEADLESS_SCRIPT


def test_la802_timeout_interrupts_slow_attack():
    def slow(x):
        time.sleep(10)
        return {"done": True}

    t0 = time.time()
    with pytest.raises(AttackTimeoutError):
        _run_attack_with_timeout(slow, 1, None)
    assert time.time() - t0 < 5


def test_la802_fast_attack_completes_marked():
    def fast(x):
        return {"done": True}

    result = _run_attack_with_timeout(fast, 5, None)
    assert result["done"] is True
    assert result.get("timeout_enforced") is True


def test_la802_timeout_result_honest():
    from scripts.redteam.unified_attack import _timeout_result

    r = _timeout_result("angr", 300)
    assert r["failure_reason"] == "timeout"
    assert r["status"] == "failed"


def test_la805_angr_strings_hashed_not_plaintext():
    """LA-805: angr runner string evidence is hashed, never plaintext."""
    src = open("scripts/redteam/angr_runner.py").read()
    assert "sha256" in src
    assert "strings_evidence_form" in src


def test_la805_bninja_strings_hashed_not_plaintext():
    src = open("scripts/redteam/bninja_runner.py").read()
    assert "sha256" in src
    assert "strings_evidence_form" in src


def test_la801_cfg_basis_declared():
    src = open("scripts/redteam/angr_runner.py").read()
    assert "cfg_measurement_basis" in src
    assert "analysis_completion_not_coverage" in src


def test_la801_symbolic_depth_declared():
    src = open("scripts/redteam/angr_runner.py").read()
    assert "symbolic_depth_bounded" in src
    assert "symbolic_probe_steps" in src


def test_la801_success_rate_basis_honest():
    src = open("scripts/redteam/angr_runner.py").read()
    assert "uncalibrated_weighted_heuristic_not_measured_attack_success" in src


def test_la804_response_field_validation():
    src = open("scripts/redteam/llm_runner.py").read()
    assert "outside [0,1]" in src
    assert "measurement_validated" in src
    assert "malformed_response: invalid measurement fields" in src
