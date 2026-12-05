"""LA-101 regression pins: JIT pages must be write-then-execute, never RWX."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "jit.rs")).read()


def _code_only(src):
    return re.sub(r"//[^\n]*", "", src)


def test_allocation_is_not_rwx():
    """The allocate_executable body must never request ReadWriteExec."""
    src = _src()
    idx = src.index("fn allocate_executable")
    block = _code_only(src[idx:idx + 1400])
    assert "ReadWriteExec" not in block


def test_jitcode_new_seals_read_exec():
    src = _src()
    idx = src.index("pub fn new(code: &[u8])")
    block = _code_only(src[idx:idx + 1400])
    assert "ReadExec" in block


def test_wipe_paths_restore_writable():
    """Scrubbing RX memory faults — every wipe path must transition first."""
    src = _code_only(_src())
    idx = src.index("pub unsafe fn execute_template")
    block = src[idx:idx + 1600]
    assert "ReadWrite" in block, "execute_template wipe_after must restore write access"
    idx = src.index("impl Drop for JitCode")
    block = src[idx:idx + 700]
    assert "ReadWrite" in block, "JitCode::drop must restore write access before scrubbing"


def test_no_rwx_anywhere_in_module():
    src = _code_only(_src())
    # ReadWriteExec may legitimately appear nowhere in the JIT module now.
    assert "ReadWriteExec" not in src
