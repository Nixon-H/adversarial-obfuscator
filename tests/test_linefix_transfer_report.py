"""LA-935 regression pins: arm-size validation in transfer inference."""
import sys

sys.path.insert(0, ".")


def test_la935_inference_validity_declared():
    src = open("scripts/transfer/report.py").read()
    assert "inference_validity" in src
    assert "degraded_small_sample_exploratory_only" in src


def test_la935_undersized_arms_tracked():
    src = open("scripts/transfer/report.py").read()
    assert "undersized_arms" in src
    assert "MIN_BUILDS_PER_ARM" in src


def test_la934_artifacts_embedded():
    src = open("scripts/transfer/report.py").read()
    assert "attack_artifacts" in src
    assert "sha256" in src


def test_la934_build_timing_recorded():
    src = open("scripts/transfer/report.py").read()
    assert "build_timing" in src


def test_la911_toolchain_skips_are_invalid_not_neutral_evidence():
    from scripts.transfer.measure import (
        apply_invalid_evidence_gate, falsification_verdict, recovery_evidence_summary)
    recoveries = {
        ("h:0", "h:0"): {"status": "ok"},
        ("h:0", "h:1"): {"status": "skipped", "reason": "ghidra-not-found"},
        ("h:1", "h:0"): {"status": "skipped", "reason": "compile-failed: missing compiler"},
    }
    summary = recovery_evidence_summary(recoveries)
    assert summary["complete"] is False
    assert summary["invalid_cells"] == 2
    assert summary["invalid_reason_counts"]["ghidra-not-found"] == 1
    verdict = falsification_verdict([0.0] * 6, [1.0] * 6)
    assert verdict["claim_transfer_resistance"] is True
    gated = apply_invalid_evidence_gate(verdict, summary)
    assert gated["claim_transfer_resistance"] is False
    assert gated["evidence_gate"] == "invalid_incomplete_evidence"
    assert "INVALID-INCOMPLETE-EVIDENCE" in gated["verdict"]


def test_la911_report_integrates_completeness_gate():
    src = open("scripts/transfer/report.py").read()
    assert "recovery_evidence_summary" in src
    assert "apply_invalid_evidence_gate" in src
    assert "degraded_invalid_incomplete_evidence_exploratory_only" in src
    assert 'if e.get("T") is not None' in src


def test_la911_experiment_integrates_completeness_gate():
    src = open("scripts/transfer/experiment.py").read()
    assert "evidence_completeness" in src
    assert "apply_invalid_evidence_gate" in src
    assert 'if e.get("T") is not None' in src
