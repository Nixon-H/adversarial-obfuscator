"""LA-067/068 regression pins."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_abi_suite_builds_on_demand():
    """LA-067: the ctypes suite must not silently skip when the library is
    absent — it builds from in-tree sources and only skips toolchain-less
    environments."""
    src = open(os.path.join(REPO, "native", "test_core_abi.py")).read()
    assert "_build_default_so" in src
    assert "native library not found" not in src


def test_build_script_tracks_simd_header():
    """LA-068: editing simd_vm.h must invalidate the build."""
    src = open(os.path.join(REPO, "runtime", "build.rs")).read()
    assert 'with_extension("h")' in src
    assert "simd_hdr" in src


def test_build_script_strips_windows_verbatim_prefix():
    """`canonicalize()` on Windows yields `\\\\?\\D:\\...` verbatim paths.
    MinGW's gcc re-serializes argv for cc1 through a POSIX-flavoured quoting
    layer the verbatim prefix does not survive, so the compile dies with
    `cc1.exe: fatal error: \\simd_vm.c: No such file or directory` — the
    windows `make relay` failures of 2026-12-11/14.  The canonicalized path
    must pass through the dunce-style strip before feeding the toolchain."""
    src = open(os.path.join(REPO, "runtime", "build.rs")).read()
    assert "strip_verbatim_prefix" in src
    assert 'strip_prefix(r"\\\\?\\")' in src
    # The strip must guard the overlong/trailing-dot cases where verbatim
    # semantics are load-bearing, not strip blindly.
    assert "needs_verbatim" in src
