"""LA-904 regression pins: subprocess-isolated artefact exercise."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.artefact_gate import SYNTH_TASKS, check_one


def _whole_clamp01_module(target_source):
    return target_source + "\n" + "\n".join(SYNTH_TASKS["clamp01"]["siblings"])


def test_la904_normal_artefact_passes(tmp_path):
    correct = "def clamp01(x):\n    return max(0.0, min(1.0, x))\n"
    # LA-904's hardened child worker compares verdict-vector multisets for the
    # WHOLE original module, including sibling functions.  The older fixture
    # supplied only the target and therefore really was missing sibling
    # behaviour.  A normal artefact is the full module with a semantically
    # correct target implementation.
    whole = _whole_clamp01_module(correct)
    fails = check_one("synthetic/clamp01", whole, SYNTH_TASKS["clamp01"]["props"], 0, str(tmp_path), seed=1)
    assert fails == []


def test_la904_broken_artefact_fails(tmp_path):
    broken = _whole_clamp01_module("def clamp01(x):\n    return 999\n")
    fails = check_one("synthetic/clamp01", broken, SYNTH_TASKS["clamp01"]["props"], 0, str(tmp_path), seed=1)
    assert len(fails) >= 1
    assert any("verdict vector" in f or "target-corruption" in f for f in fails), fails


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
