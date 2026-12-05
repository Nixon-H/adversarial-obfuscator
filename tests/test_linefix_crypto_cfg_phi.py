"""LA-056 regression pins: crypto-CFG block wrapping must keep phi nodes
at the real merge point with correct predecessor labels."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import re
import shutil
import subprocess
import tempfile

IR = '''target triple = "x86_64-pc-linux-gnu"

define i32 @f(i32 %x) {
entry:
  %c = icmp eq i32 %x, 1
  br i1 %c, label %aa, label %bb
aa:
  br label %join
bb:
  br label %join
join:
  %p = phi i32 [ 1, %aa ], [ 2, %bb ]
  ret i32 %p
}
'''


def _transform():
    from llvmgen.passes import apply_crypto_checkpointing
    return apply_crypto_checkpointing(IR)


def test_phi_lives_in_wrapper_not_body():
    """The merge point moves to the wrapper — the phi must be there, not
    stranded in the creal body where its labels are meaningless."""
    out = _transform()
    m = re.search(r'^join:\n((?:\s+.*\n)+?)\s*br i1', out, re.M)
    assert m, "join wrapper not found"
    assert "phi" in m.group(1), "phi missing from wrapper head"


def test_phi_labels_name_real_predecessors():
    """Incoming labels must be the creal bodies — the actual immediate
    predecessors — never the wrapper names."""
    out = _transform()
    phi = next(ln for ln in out.splitlines() if "phi" in ln)
    labels = re.findall(r"%([\w.$]+)\s*\]", phi)
    for lbl in labels:
        assert lbl.startswith("creal"), f"phi references {lbl} — not an immediate predecessor"
    assert "%aa" not in phi and "%bb" not in phi


def test_transformed_output_verifies_in_llvm():
    if not shutil.which('llvm-as'):
        return
    out = _transform()
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ll', delete=False) as f:
        f.write(out)
        path = f.name
    try:
        r = subprocess.run(['llvm-as', path, '-o', os.devnull],
                           capture_output=True, text=True)
        assert r.returncode == 0, f"llvm-as rejected: {r.stderr[:120]}"
    finally:
        os.unlink(path)


def test_phi_first_block_structure():
    """Phis must precede all non-phi instructions in their block."""
    out = _transform()
    m = re.search(r'^join:\n((?:\s+.*\n)+?)\s*br i1', out, re.M)
    lines = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    saw_nonphi = False
    for ln in lines:
        if "phi" in ln:
            assert not saw_nonphi, "phi appears after non-phi instruction"
        else:
            saw_nonphi = True
