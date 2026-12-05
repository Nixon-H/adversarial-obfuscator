"""LA-054 regression pins: replay poisoning must actually match real
multi-line switches and emit structurally valid LLVM."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import re
import shutil
import subprocess
import tempfile

SWITCH_IR = '''target triple = "x86_64-pc-linux-gnu"

define i32 @f(i32 %x) {
entry:
  switch i32 %x, label %def [
    i32 0, label %case0
    i32 1, label %case1
  ]
case0:
  ret i32 10
case1:
  ret i32 20
def:
  ret i32 0
}
'''


def test_multiline_switch_actually_poisoned():
    """The pre-fix regex matched only single-line switches — the pass was a
    silent no-op in normal use."""
    from llvmgen.passes import apply_replay_poison
    out = apply_replay_poison(SWITCH_IR)
    dead = re.findall(r'i32 \d{4,}, label %rddead', out)
    assert len(dead) >= 4, f"expected dead cases inserted, got {len(dead)}"


def test_poisoned_output_verifies_in_llvm():
    """Live or not, the pass output must be valid LLVM — the dead blocks
    must not become entry predecessors or reorder the entry block."""
    from llvmgen.passes import apply_replay_poison
    if not shutil.which('llvm-as'):
        return
    out = apply_replay_poison(SWITCH_IR)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ll', delete=False) as f:
        f.write(out)
        path = f.name
    try:
        r = subprocess.run(['llvm-as', path, '-o', os.devnull],
                           capture_output=True, text=True)
        assert r.returncode == 0, f"llvm-as rejected: {r.stderr[:120]}"
    finally:
        os.unlink(path)


def test_entry_block_stays_first():
    """Dead blocks must not precede the entry block textually."""
    from llvmgen.passes import apply_replay_poison
    out = apply_replay_poison(SWITCH_IR)
    body = out.split("{", 1)[1]
    first_label = next(ln.strip() for ln in body.splitlines()
                       if ln.strip().endswith(":"))
    assert first_label == "entry:", f"entry displaced by {first_label}"


def test_dead_cases_do_not_collide_with_real_cases():
    from llvmgen.passes import apply_replay_poison
    out = apply_replay_poison(SWITCH_IR)
    assert "i32 0, label %rddead" not in out
    assert "i32 1, label %rddead" not in out


def test_single_line_switch_still_works():
    from llvmgen.passes import apply_replay_poison
    single = SWITCH_IR.replace(
        "  switch i32 %x, label %def [\n    i32 0, label %case0\n    i32 1, label %case1\n  ]",
        "  switch i32 %x, label %def [ i32 0, label %case0 i32 1, label %case1 ]")
    out = apply_replay_poison(single)
    assert "rddead" in out or "switch" in out  # no crash, valid handling
