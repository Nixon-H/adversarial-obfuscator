"""LA-176 regression pins: self-contained lowering never clobbers payload
bindings that collide with shim `_nxk_*` names — the prefix escalates
deterministically, and the no-collision path is byte-identical in shape."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _run(src):
    import io, contextlib
    import obfuscator.lowering as lw
    out, n = lw.lower_source_self_contained(src, lw.DEFAULT_ON)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(out, {})
    return buf.getvalue().strip().splitlines(), out, n


def test_collision_payload_binding_preserved():
    src = '''
def _nxk_len(x):
    return 999

def use():
    return len([1, 2, 3]) + len("ab")

print(use())
print(_nxk_len([]))
'''
    lines, out, n = _run(src)
    assert n > 0
    assert lines == ["5", "999"]


def test_no_collision_keeps_standard_prefix():
    src = 'def use():\n    return len([1, 2])\n\nprint(use())\n'
    lines, out, n = _run(src)
    assert lines == ["2"]
    assert "_nxk_len" in out and "_nxk2_" not in out


def test_escalated_prefix_is_deterministic():
    import obfuscator.lowering as lw
    src = 'def _nxk_len(x):\n    return 0\nprint(len([1]))\n'
    out1, _ = lw.lower_source_self_contained(src, lw.DEFAULT_ON)
    out2, _ = lw.lower_source_self_contained(src, lw.DEFAULT_ON)
    assert out1 == out2, "prefix selection must be reproducible"
