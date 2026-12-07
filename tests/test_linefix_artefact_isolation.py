"""LA-904 regression pins: subprocess-isolated artefact exercise."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.artefact_gate import SYNTH_TASKS, check_one


def test_la904_normal_artefact_passes(tmp_path):
    correct = "def clamp01(x):\n    return max(0.0, min(1.0, x))\n"
    fails = check_one("synthetic/clamp01", correct, SYNTH_TASKS["clamp01"]["props"], 0, str(tmp_path), seed=1)
    assert fails == []


def test_la904_broken_artefact_fails(tmp_path):
    broken = "def clamp01(x):\n    return 999\n"
    fails = check_one("synthetic/clamp01", broken, SYNTH_TASKS["clamp01"]["props"], 0, str(tmp_path), seed=1)
    assert len(fails) >= 1


def test_la904_timeout_is_failure_not_stall(tmp_path):
    hostile = "while True:\n    pass\n"
    import time
    t0 = time.monotonic()
    fails = check_one("synthetic/hostile_probe", hostile, [lambda f: True], 0, str(tmp_path), seed=1)
    dt = time.monotonic() - t0
    assert any("timed out" in f for f in fails)
    assert dt < 30.0


def test_la904_module_level_code_in_child():
    src = open("scripts/transfer/artefact_gate.py").read()
    assert "exercise_artefact_worker" in src
    assert "subprocess.run" in src


def test_la904_origin_filtering():
    src = open("scripts/transfer/artefact_gate.py").read()
    assert '__module__' in src
