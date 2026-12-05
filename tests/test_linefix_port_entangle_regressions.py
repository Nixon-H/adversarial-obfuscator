"""LA-034 regression pins: hard-exit timing mode must terminate execution,
not corrupt-then-continue like soft mode."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

IR = "define i32 @main() {\nentry:\n  ret i32 0\n}\n"


def _embed(hard):
    from irgen.port_entangle import PortEntanglementPass
    return PortEntanglementPass().embed_timing_check(
        IR, {'timing_hard_exit': hard, 'timing_threshold': 1000})


def test_hard_mode_traps():
    out = _embed(True)
    assert 'call void @llvm.trap()' in out
    assert 'unreachable' in out


def test_hard_mode_never_falls_through():
    """The exit block must not branch back into checked normal execution."""
    out = _embed(True)
    # extract the exit block region
    idx = out.index('pe_exit_')
    block = out[idx:idx + 400]
    assert 'br label %pe_checked' not in block.split('pe_checked_')[0] or \
        'llvm.trap' in block.split('br label %pe_checked')[0]
    # stronger: the trap precedes any terminator and unreachable follows
    assert 'call void @llvm.trap()\n  unreachable' in out


def test_soft_mode_unchanged():
    """Feature preservation: soft mode still corrupts and continues — no trap."""
    out = _embed(False)
    body = out.replace('declare void @llvm.trap()', '')
    assert 'call void @llvm.trap()' not in body
    assert 'pe_slow_' in out
    assert 'call void @__corrupt_key()' in out


def test_modes_differ():
    """Regression sensitivity: the two modes must now differ semantically."""
    assert _embed(True) != _embed(False)
