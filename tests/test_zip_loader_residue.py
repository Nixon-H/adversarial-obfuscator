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
    """Flock liveness (2026-12-10): pid-liveness was wrong because the
    fork-guard means the surviving process is never the bootstrap pid, so
    live extraction roots read as dead and were reaped mid-execution.  The
    correct invariant: a dir whose marker is flock-held is live and must
    survive; the lock is inherited across fork and released on any death.
    This test holds the lock exactly as a running artifact does."""
    import fcntl
    live = tempfile.mkdtemp(prefix="app_")
    fh = open(os.path.join(live, ".nx-pid"), "w")
    try:
        fh.write(str(os.getpid()))
        fh.flush()
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        _run(packed_two_layer)
        assert os.path.exists(live), "reaper deleted a flock-held (live) extraction root"
    finally:
        fh.close()
        shutil.rmtree(live, ignore_errors=True)


def test_reaper_removes_unlocked_dirs(packed_two_layer):
    """The complement: a marker with no flock holder is residue -- even if
    the pid inside happens to be alive (the fork-guard means a live pid in
    the marker proves nothing).  Death releases locks no matter how the
    process dies, so absence of the lock is the safe reap signal."""
    dead = tempfile.mkdtemp(prefix="app_")
    try:
        with open(os.path.join(dead, ".nx-pid"), "w") as fh:
            fh.write(str(os.getpid()))  # live pid, but NO lock: residue shape
        _run(packed_two_layer)
        assert not os.path.exists(dead), "reaper preserved an unlocked extraction root"
    finally:
        shutil.rmtree(dead, ignore_errors=True)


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


def test_early_dumpable_hardening_in_template():
    """AUD-6 (2026-12-10): gdb attach succeeded for the first ~3.4s of a
    --package all artefact's life because memguard lives in the innermost
    loader, behind the whole layer-traversal cost.  A debugger attached in
    the window stays attached through decryption.  The zip template must
    apply PR_SET_DUMPABLE in its first executable code."""
    from obfuscator.core.sources import ZIP_LOADER_TEMPLATE
    head = ZIP_LOADER_TEMPLATE[:ZIP_LOADER_TEMPLATE.find('%(VAR_PAYLOAD)s')]
    assert 'prctl(4, 0, 0, 0, 0)' in head, (
        "early PR_SET_DUMPABLE missing before payload decode in zip template")
    assert 'RLIMIT_CORE' in head


def test_attach_blocked_during_bootstrap(packed_two_layer):
    """End-to-end: a same-uid gdb attach attempt inside the first fraction
    of a second of execution must fail with EPERM/EACCES, not yield a
    backtrace.  Skipped where gdb is absent."""
    import shutil as _sh
    if not _sh.which("gdb"):
        return
    import subprocess as _sp, time as _t
    p = _sp.Popen(["python3", packed_two_layer], stdout=_sp.PIPE, stderr=_sp.PIPE)
    try:
        _t.sleep(0.3)
        if p.poll() is not None:
            return  # payload too fast to measure; template pin above covers it
        r = _sp.run(["gdb", "-p", str(p.pid), "-batch", "-ex", "bt 1",
                     "-ex", "detach", "-ex", "quit"],
                    capture_output=True, timeout=20)
        assert b"Operation not permitted" in r.stderr or b"not permitted" in r.stderr.lower(), (
                "gdb attach during bootstrap was not blocked: %r" % r.stderr[:120])
    finally:
        try: p.kill()
        except Exception: pass
        p.wait()
