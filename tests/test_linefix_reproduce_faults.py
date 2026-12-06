"""LA-938: reproduction fault injection is target-confined and asserted.

Plain global string replacement silently no-opped when target text was
absent, and 'total += v' being a prefix of sibling 'total += v * 2'
corrupted unintended code.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_absent_fault_raises_never_silent():
    from scripts.transfer.reproduce import _inject_faults
    try:
        _inject_faults("def f():\n    pass\n", "", [("absent", "x")])
        raise SystemExit("silent no-op was LA-938")
    except AssertionError:
        pass


def test_prefix_collision_cannot_corrupt_siblings():
    from scripts.transfer.reproduce import _inject_faults, SYNTH
    t = SYNTH["sumselected"]
    sib = "\n".join(t["siblings"])
    out = _inject_faults(t["target"], sib, [("total += v", "total += v * 2")])
    assert out.endswith(sib), "sibling bytes must be untouched"


def test_positive_control_target_receives_fault():
    from scripts.transfer.reproduce import _inject_faults, SYNTH
    t = SYNTH["sumselected"]
    out = _inject_faults(t["target"], "", [("total = 0", "total = 1")])
    assert "total = 1" in out[:len(t["target"]) + 10]


def test_ambiguous_fault_raises():
    from scripts.transfer.reproduce import _inject_faults
    target = "x = 1\nx = 1\n"
    try:
        _inject_faults(target, "", [("x = 1", "x = 2")])
        raise SystemExit("ambiguous faults must not calibrate")
    except AssertionError:
        pass
