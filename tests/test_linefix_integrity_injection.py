"""LA-048/049 regression pins: exit ABI correctness and constructor
composition safety in integrity injection."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import shutil
import subprocess
import tempfile


WITH_CTOR = """@llvm.global_ctors = appending global [1 x { i32, ptr, ptr }] [{ i32, ptr, ptr } { i32 65535, ptr @other_init, ptr null }]

declare void @other_init()

define i32 @main() {
  ret i32 0
}
"""

PLAIN = "define i32 @main() {\n  ret i32 0\n}\n"


def test_exit_declared_void_noreturn():
    """LA-048: exit is void noreturn in C/POSIX — the i32-returning
    declaration was an ABI violation."""
    from llvmgen.integrity import inject_integrity_check
    out = inject_integrity_check(PLAIN)
    assert 'declare void @exit(i32) noreturn' in out
    assert 'call void @exit(i32 -1)' in out
    assert 'declare i32 @exit' not in out


def _llvm_as_accepts(text):
    if not shutil.which('llvm-as'):
        return None
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ll', delete=False) as f:
        f.write(text)
        path = f.name
    try:
        r = subprocess.run(['llvm-as', path, '-o', os.devnull],
                           capture_output=True, text=True)
        return r.returncode == 0
    finally:
        os.unlink(path)


def test_plain_injection_assembles():
    from llvmgen.integrity import inject_integrity_check
    ok = _llvm_as_accepts(inject_integrity_check(PLAIN))
    if ok is not None:
        assert ok


def test_existing_ctors_merged_not_duplicated():
    """LA-049: composing with constructor-using instrumentation must merge
    into one global_ctors array, not emit a duplicate definition."""
    from llvmgen.integrity import inject_integrity_check
    out = inject_integrity_check(WITH_CTOR)
    ctor_defs = [ln for ln in out.splitlines()
                 if ln.strip().startswith('@llvm.global_ctors')]
    assert len(ctor_defs) == 1
    assert '[2 x { i32, ptr, ptr }]' in ctor_defs[0]
    assert '@other_init' in ctor_defs[0]
    assert '@__shadow_integrity_check' in ctor_defs[0]


def test_merged_composition_assembles():
    from llvmgen.integrity import inject_integrity_check
    ok = _llvm_as_accepts(inject_integrity_check(WITH_CTOR))
    if ok is not None:
        assert ok


def test_shadow_symbol_collision_fails_closed():
    """Composing with already-instrumented input must fail honestly, not
    emit duplicate-symbol invalid LLVM."""
    import pytest
    from llvmgen.integrity import inject_integrity_check
    once = inject_integrity_check(PLAIN)
    with pytest.raises(ValueError, match="collides"):
        inject_integrity_check(once)
