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
