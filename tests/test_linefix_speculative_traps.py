"""LA-055 regression pins: the speculative-trap noise must be on the
UNEXPECTED edge — the legitimate true path must bypass it."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import re

IR = '''target triple = "x86_64-pc-linux-gnu"

define i32 @f(i32 %x) {
entry:
  %c = icmp eq i32 %x, 1
  br i1 %c, label %tt, label %ff
tt:
  ret i32 10
ff:
  ret i32 20
}
'''


def _transform():
    from llvmgen.passes import apply_speculative_traps
    return apply_speculative_traps(IR)


def test_legitimate_edge_bypasses_trap():
    """llvm.expect returns its argument, so the branch condition IS the
    original condition; when true the program must reach the real dispatch
    directly.  The pre-fix branch inverted this."""
    out = _transform()
    m = re.search(r'br i1 %\S+, label %(\S+), label %(\S+)', out)
    assert m, "transformed conditional branch missing"
    true_edge, false_edge = m.group(1), m.group(2)
    assert true_edge.startswith("real_check"), \
        f"legitimate edge goes to {true_edge} — trap still on true path"
    assert false_edge.startswith("spec_trap"), \
        f"unexpected edge goes to {false_edge}"


def test_real_dispatch_preserves_original_targets():
    """The real_check block must branch on the original condition to the
    original true/false labels — semantics preserved."""
    out = _transform()
    m = re.search(r'real_check\S*:\s*\n\s*br i1 (%\S+), label %(\S+), label %(\S+)', out)
    assert m, "real_check dispatch missing"
    assert m.group(1) == "%c"
    assert m.group(2) == "tt"
    assert m.group(3) == "ff"


def test_trap_path_rejoins_real_dispatch():
    out = _transform()
    trap_section = re.search(r'spec_trap\S*:\n((?:\s+%\w+.*\n|\s+store.*\n|\s+br.*\n)+)', out)
    assert trap_section, "spec trap block missing"
    assert re.search(r'br label %real_check', trap_section.group(0))


def test_transform_still_applies():
    out = _transform()
    assert "spec_trap" in out
    assert "llvm.expect" in out
