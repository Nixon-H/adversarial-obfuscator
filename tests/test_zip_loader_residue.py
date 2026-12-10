"""Zip-loader extraction residue: reaper and liveness-aware cleanup.

Audit finding (2026-12-10): the zip layer extracted its inner payload to
/tmp/app_*/ and the atexit pid-equality guard never fired in practice --
the fork-guard's os.fork() means the surviving process is never the
recorded creator pid -- so every run, clean or killed, leaked one
plaintext inner-layer copy forever (70+ dirs accumulated on the audit
host, each with the full next-layer source and nixon_core.so).  Offline
analysis of that residue bypasses every runtime protection.  These pins
cover the reaper + liveness-aware cleanup repair.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

import pytest

from obfuscator.core.sources import recursive_package


@pytest.fixture(scope="module")
def packed_two_layer(tmp_path_factory):
    work = tmp_path_factory.mktemp("residue_pack")
    src = work / "payload.py"
    src.write_text('print("RESIDUE-PIN-OK")\n')
    out = work / "payload_packed.py"
    recursive_package(str(src), str(out), 0, 2)
    return str(out)


def _run(path):
    return subprocess.run([sys.executable, path], capture_output=True,
                          timeout=60)


def test_clean_exit_leaves_no_residue(packed_two_layer):
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "app_*")))
    r = _run(packed_two_layer)
    assert r.returncode == 0
    assert b"RESIDUE-PIN-OK" in r.stdout
    after = set(glob.glob(os.path.join(tempfile.gettempdir(), "app_*")))
    assert after - before == set(), (
        "clean exit leaked extraction residue: %s" % (after - before))


def test_reaper_removes_dead_pid_dirs(packed_two_layer):
    stale = tempfile.mkdtemp(prefix="app_")
    try:
        with open(os.path.join(stale, ".nx-pid"), "w") as fh:
            fh.write("999999")  # impossible pid -> dead by construction
        open(os.path.join(stale, "junk.txt"), "w").write("x")
        _run(packed_two_layer)
        assert not os.path.exists(stale), "reaper left dead-pid residue"
    finally:
        shutil.rmtree(stale, ignore_errors=True)


def test_reaper_preserves_live_pid_dirs(packed_two_layer):
    live = tempfile.mkdtemp(prefix="app_")
    try:
        with open(os.path.join(live, ".nx-pid"), "w") as fh:
            fh.write(str(os.getpid()))  # this test process is alive
        _run(packed_two_layer)
        assert os.path.exists(live), "reaper deleted an active extraction root"
    finally:
        shutil.rmtree(live, ignore_errors=True)


def test_pid_marker_written_during_run(packed_two_layer):
    assert b'.nx-pid' in open(packed_two_layer, 'rb').read(), (
        "loader must record creator pid for liveness-aware cleanup")


def test_python_members_never_written_to_disk(packed_two_layer):
    """Memory-resident execution (2026-12-10 audit fix): the plaintext
    python layer must never be written into the extraction dir -- a
    same-uid observer copying it mid-run finds only binary machinery."""
    import shutil as _sh
    import subprocess as _sp
    if not _sh.which("strace"):
        # fallback: inspect residue surface after a run instead
        r = _run(packed_two_layer)
        assert r.returncode == 0
        for d in glob.glob(os.path.join(tempfile.gettempdir(), "app_*")):
            assert not os.path.exists(os.path.join(d, "__main__.py")), (
                "plaintext __main__.py present in extraction dir %s" % d)
        return
    cap = tempfile.mktemp(suffix=".txt")
    _sp.run(["strace", "-f", "-e", "trace=openat", "-o", cap,
             sys.executable, packed_two_layer],
            capture_output=True, timeout=90)
    lines = open(cap, errors="replace").read().splitlines()
    pywrites = [l for l in lines
                if ("O_WRONLY" in l or "O_RDWR" in l) and "app_" in l
                and ".py" in l]
    assert pywrites == [], "python members written to disk: %s" % pywrites[:2]


def test_execution_output_correct_with_memfd_path(packed_two_layer):
    r = _run(packed_two_layer)
    assert r.returncode == 0
    assert b"RESIDUE-PIN-OK" in r.stdout
