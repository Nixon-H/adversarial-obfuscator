"""Behavioural verification of the memguard enforcement effect.

The structural pin (test_memguard.py) establishes the snippet leads the
loader. This module establishes the EFFECT: after prctl(PR_SET_DUMPABLE, 0)
a parent process genuinely cannot open the child's /proc/<pid>/mem — the
cheap recovery channel the hardening exists to close. Controlled subprocess
only; nothing leaves the test host.
"""
import os
import subprocess
import sys
import time

import pytest

_CHILD = '''
import ctypes, ctypes.util, os, sys, time
mode = sys.argv[1]
if mode == "hardened":
    libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
    libc.prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE, 0
print(os.getpid(), flush=True)
time.sleep(8)
'''


def _parent_can_open_mem(pid: int) -> bool:
    try:
        fd = os.open("/proc/%d/mem" % pid, os.O_RDONLY)
        os.close(fd)
        return True
    except OSError:
        return False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="procfs semantics are Linux-specific")
def test_prctl_dumpable_zero_blocks_proc_mem_read():
    """Control first: an unhardened child IS readable (the attack exists);
    a hardened child must refuse the same open with EACCES."""
    results = {}
    for mode in ("unhardened", "hardened"):
        proc = subprocess.Popen(
            [sys.executable, "-c", _CHILD, mode],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            pid = int(proc.stdout.readline().strip())
            time.sleep(0.3)
            results[mode] = _parent_can_open_mem(pid)
        finally:
            proc.kill()
            proc.wait()
    # LA-1275: the control depends on host ptrace/procfs policy -- a
    # hardened host (Yama, restricted procfs) makes the control itself
    # impossible, which is an environment property, not a memguard defect.
    # Skip honestly rather than fail or fabricate.
    if results["unhardened"] is not True:
        pytest.skip(
            "host procfs policy already restricts cross-process memory reads "
            "-- the attack premise cannot be established here, so hardening "
            "cannot be measured")
    assert results["hardened"] is False, \
        "hardened child memory remained readable: PR_SET_DUMPABLE did not close the procfs channel"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="procfs semantics are Linux-specific")
def test_emitted_snippet_applies_and_reports(tmp_path):
    """The snippet the loader embeds must apply both controls and record
    verifiable outcomes, not silently no-op."""
    from obfuscator.memguard import emit_snippet
    report = tmp_path / "memreport.txt"
    env = dict(os.environ)
    env["NIXON_MEM_REPORT"] = str(report)
    r = subprocess.run([sys.executable, "-c", emit_snippet()],
                       env=env, capture_output=True, timeout=30)
    assert r.returncode == 0, "snippet execution failed: %s" % r.stderr[-300:]
    text = report.read_text()
    assert "dumpable=ok" in text, "snippet did not verify dumpable control: %s" % text
    assert "core_limit=0" in text, "snippet did not verify core limit: %s" % text
