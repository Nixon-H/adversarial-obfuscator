"""LA-062 regression pins: the native ABI harness must cover the FHE and
ORAM exports, and the handles must be destructible without leaking."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import shutil
import subprocess

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_harness_covers_fhe_and_oram():
    src = open(os.path.join(REPO, "native", "core_abi_test.cpp")).read()
    assert "test_fhe_batch_roundtrip_and_bounds" in src
    assert "test_oram_read_write_roundtrip" in src
    assert "FHE_add_batch" in src and "ORAM_access" in src


def test_destructor_exports_exist():
    """Coverage immediately surfaced the leak: no FHE/ORAM destructor
    exports existed, so every handle leaked.  They must exist now."""
    src = open(os.path.join(REPO, "native", "core.cpp")).read()
    assert "void FHE_del(void* handle)" in src
    assert "void ORAM_del(void* handle)" in src


def test_harness_builds_and_passes_under_asan(tmp_path):
    if not shutil.which("g++"):
        pytest.skip("no C++ compiler")
    import sys as _sys
    if not _sys.platform.startswith("linux"):
        # The harness is a Linux-facing artifact (/proc maps, ASan/LSan
        # invocation documented in its header). macOS clang-ASan aborts at
        # startup on runtime-library ordering — a toolchain property, not a
        # property of the code under test. The memory-safety contract is
        # enforced on Linux CI and workstations; the structural pins above
        # still run everywhere.
        pytest.skip("sanitizer harness is Linux-scoped")
    out = os.path.join(str(tmp_path), "abi_test")
    build = subprocess.run(
        ["g++", "-std=c++17", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
         "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
         os.path.join(REPO, "native", "core_abi_test.cpp"),
         os.path.join(REPO, "native", "core.cpp"),
         os.path.join(REPO, "native", "whitebox_feistel.cpp"),
         "-o", out],
        capture_output=True, text=True, timeout=280)
    assert build.returncode == 0, build.stderr[-300:]
    env = dict(os.environ)
    env["ASAN_OPTIONS"] = "detect_leaks=1"
    env["UBSAN_OPTIONS"] = "halt_on_error=1"
    run = subprocess.run([out], capture_output=True, text=True, timeout=120, env=env)
    assert run.returncode == 0, run.stdout[-300:] + run.stderr[-300:]
    # LeakSanitizer reporting is reliable on Linux; macOS ASan either lacks
    # leak detection or reports platform-runtime noise outside this code's
    # control.  The leak-free invariant is enforced where it is meaningful.
    import sys as _sys
    if _sys.platform.startswith("linux"):
        assert "leaked" not in run.stderr
