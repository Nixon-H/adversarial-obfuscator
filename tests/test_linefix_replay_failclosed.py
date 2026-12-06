"""LA-295 regression pins: attack-replay regressions must trip the
error-count gate — a detected regression cannot exit successfully."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage_attack_replay.py")


def test_mismatch_logs_error():
    src = open(STAGE).read()
    assert 'log("ERROR", f"attack replay regression:' in src


def test_match_path_unchanged():
    src = open(STAGE).read()
    assert "ATTACK REPLAY REPORT" in src
    assert "Average similarity" in src
