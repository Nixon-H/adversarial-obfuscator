"""LA-918 regression pins: survivor-bias visibility in transfer inference."""
import sys

sys.path.insert(0, ".")


def test_la918_exclusion_analysis_present():
    src = open("scripts/transfer/experiment.py").read()
    assert "exclusion_analysis" in src
    assert "survivor_bias_note" in src


def test_la918_per_arm_exclusions():
    src = open("scripts/transfer/experiment.py").read()
    assert "per_arm_excluded" in src
    assert "exclusion_rate" in src
