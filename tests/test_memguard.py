"""§4 anti-dump control: the shipped artefact must refuse external memory reads.

Measured 2026-11-18, before the control existed: a protected artefact exposed
its own payload secrets in `rw-p [anon]` pages for 91% of its lifetime, and a
parent process reading `/proc/<pid>/mem` recovered 4/4 secrets on the
`inventory` target. This test pins the control that closes that channel.

The control is `PR_SET_DUMPABLE=0` in the emitted loader (obfuscator/memguard.py),
plus `RLIMIT_CORE=0` so a crash cannot write a heap image. Verified directly in
scripts/verify_dumpable.py; asserted here so a regression in the loader is
caught rather than shipped.

This test deliberately does NOT assert "memory is clean" -- it asserts the
external channel is closed. A process can always read its own memory, and
CPython cannot guarantee erasure. Claiming more than that would be false.
"""
import os
import subprocess
import sys
import tempfile
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── 1. the snippet is emitted into every loader ───────────────────────────

def test_memguard_snippet_is_emitted_in_the_loader():
    import obfuscator.core.pipeline as pipeline
    src, _blobs, _fb = pipeline.generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": "", "android": ""},
        b"", "11" * 32, section_split=True)
    assert "_nx_mem_harden" in src, "anti-dump snippet missing from loader"
    assert "prctl(4, 0" in src, "PR_SET_DUMPABLE not applied"
    assert "RLIMIT_CORE" in src, "core limit not applied"


def _first_plaintext_invocation(src):
    """Position of the first invocation that can materialise payload plaintext.

    Invocation lines only -- definitions and comments do not execute.  The
    plaintext boundary in the loader is the decode/decrypt/decompress/exec
    chain that turns ciphertext into a running payload; everything ahead of
    it (including the zipfile-module integrity capture) handles ciphertext
    or structure only.
    """
    pos = 0
    for line in src.split('\n'):
        stripped = line.strip()
        if stripped and not stripped.startswith('#') and not stripped.startswith('def '):
            for needle in ('decrypt(', 'decompress(', 'exec(', 'ZipFile('):
                if needle in stripped:
                    return pos + line.index(needle)
        pos += len(line) + 1
    return len(src)


def test_memguard_enforcement_precedes_blob_operations():
    """Enforcement must land before the blob is decoded/dlopened, not after.

    Regression pin for the 3.10/3.14 CI lane hits (2026-11-30): enforcement
    lived in the loader suffix, behind the body that decodes and dlopens the
    blob, so blob plaintext could sit in memory while the process was still
    dumpable. The probe recovered a secret through that window even though
    the enforcement report showed dumpable=ok. The control now leads the
    loader; this fails if anyone moves it back behind the payload machinery.
    """
    import obfuscator.core.pipeline as pipeline
    src, _blobs, _fb = pipeline.generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": "", "android": ""},
        b"", "11" * 32, section_split=True)
    enforce_at = src.index("_NX_MEM_HARDENING = _nx_mem_harden()")
    # The loader executes top to bottom; plaintext materialises at the first
    # invocation of the decode/decrypt/exec machinery.  Measure invocation
    # lines only: the capture-before-detection gate legitimately references
    # the zipfile module earlier (it hooks the still-encrypted container --
    # ciphertext in stage-0 is not plaintext), and a bare string search hits
    # that gate and its comments rather than the decode the pin means.
    first_decode = _first_plaintext_invocation(src)
    assert enforce_at < first_decode, \
        "enforcement at %d does not precede plaintext decode at %d" % (
            enforce_at, first_decode)


def test_memguard_snippet_runs_and_reports_its_effect():
    """The snippet must actually apply the controls, and say so.

    A hardening call that silently no-ops is indistinguishable from one that
    works unless it is read back -- which is why the snippet records the
    result instead of returning None.
    """
    from obfuscator.memguard import emit_snippet
    namespace = {}
    exec(compile((emit_snippet()).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<memguard>", "exec"), namespace)
    result = namespace.get("_NX_MEM_HARDENING") or {}
    if sys.platform.startswith("linux"):
        assert result.get("dumpable") == "ok", \
            "PR_SET_DUMPABLE did not apply: %r" % (result.get("dumpable"),)
    else:
        # prctl does not exist outside Linux; the honest report records the
        # control as unavailable rather than silently pretending success.
        assert str(result.get("dumpable", "")).startswith("unavailable"), \
            "non-linux dumpable report neither applied nor honestly " \
            "unavailable: %r" % (result.get("dumpable"),)
    assert result.get("core_limit") == "0", \
        "core dump limit not zeroed: %r" % (result.get("core_limit"),)


# ── 2. the control is real: /proc/<pid>/mem becomes unreadable ────────────

@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="PR_SET_DUMPABLE and /proc/pid/mem are Linux-only")
def test_prctl_dumpable_blocks_external_memory_read():
    """Measured behaviour of PR_SET_DUMPABLE=0, as the loader relies on it."""
    workdir = tempfile.mkdtemp(prefix="dumpable-")
    script = os.path.join(workdir, "child.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(
            "import ctypes, sys, time\n"
            "libc = ctypes.CDLL('libc.so.6', use_errno=True)\n"
            "libc.prctl(4, 0, 0, 0, 0)\n"
            "sys.stdout.write('ready\\n')\n"
            "sys.stdout.flush()\n"
            "time.sleep(3)\n")
    proc = subprocess.Popen([sys.executable, script, "3"],
                            stdout=subprocess.PIPE, text=True)
    try:
        time.sleep(0.8)
        with pytest.raises(PermissionError):
            fd = os.open("/proc/%d/mem" % proc.pid, os.O_RDONLY)
            os.close(fd)
    finally:
        proc.kill()
        proc.wait()


# ── 3. end to end: a hardened artefact does not yield its secret ──────────

@pytest.mark.skipif(not os.environ.get("NIXON_E2E_NATIVE"),
                    reason="set NIXON_E2E_NATIVE=1 for the full build (~60s)")
def test_hardened_artifact_hides_its_secret_from_a_memory_probe(tmp_path, monkeypatch):
    """Build with the control, then try to steal the secret from memory.

    Before the control this recovered the target's KEY constant. The assert is
    on the recovered secret count -- and on the probe having actually read
    memory, so a broken probe cannot pass this test by reading nothing.
    """
    from pydeobsbench.memory_probe import probe_memory_extraction
    from pydeobsbench.targets import TARGETS as T

    target = T["cipher"]
    src = target["source"].rstrip() + "\n\nimport time as _t\n_t.sleep(2.0)\n"
    (tmp_path / "cipher.py").write_text(src, encoding="utf-8")
    env = dict(os.environ, NIXON_LOG_REDIRECT="0",
               PYTHONPATH=REPO, TMPDIR=str(tmp_path))
    build = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build", "cipher.py",
         "--skip-cloud", "--in-place", "--package", "native",
         "layers=25", "zips=3"],
        cwd=tmp_path, capture_output=True, text=True, timeout=900, env=env)
    assert build.returncode == 0, (build.stdout + build.stderr)[-3000:]

    art = tmp_path / "dist" / "cipher_protected.py"
    assert art.exists(), "no artefact produced"
    # The artefact self-reports which anti-dump controls the kernel accepted
    # (NIXON_MEM_REPORT). Capture it so a recovery failure says whether the
    # enforcement ever applied -- an unenforced process and a real memory
    # window need completely different fixes, and a bare secrets-hit line
    # cannot tell them apart. (Added after a single unrepeatable 3.14 CI hit
    # on 2026-11-30 that local reproduction could not recreate.)
    report_path = tmp_path / "memreport.txt"
    monkeypatch.setenv("NIXON_MEM_REPORT", str(report_path))
    result = probe_memory_extraction(str(art), target, samples=80, settle=0.01)
    report = report_path.read_text(encoding="utf-8", errors="replace") \
        if report_path.exists() else "<no enforcement report written>"

    assert result.get("ran"), "probe did not run"
    # The probe must have really looked: either it read bytes, or the process
    # refused it outright. A run that read nothing and was not blocked is a
    # broken measurement, not a clean result.
    assert result.get("bytes_read", 0) > 0 or result.get("blocked"), \
        "probe neither read memory nor was blocked: %r" % (result,)
    assert result.get("secrets_recovered", 0) == 0, \
        "anti-dump control did not prevent secret recovery: %r\n" \
        "enforcement report: %s" % (result.get("secrets_hit"), report)


# ── 4. fork-guard: plaintext lives only in a born-non-dumpable process ────

def test_fork_guard_is_emitted_after_enforcement():
    """The fork-guard must execute after enforcement, before any blob work.

    Regression pin for the fd-open race measured 2026-12-01: a /proc/<pid>/mem
    fd opened during interpreter startup keeps reading after PR_SET_DUMPABLE
    lands (the kernel checks ptrace access at open() only), so in-process
    enforcement alone cannot protect plaintext. fork() is the one mechanism
    that inherits non-dumpability -- the child is born protected. The guard
    must run AFTER the parent's prctl (or the child inherits nothing) and
    BEFORE any key derivation, blob decode or dlopen (or plaintext exists in
    the wrong process).
    """
    import obfuscator.core.pipeline as pipeline
    src, _blobs, _fb = pipeline.generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": "", "android": ""},
        b"", "11" * 32, section_split=True)
    assert "_nx_fork_guard" in src, "fork-guard missing from loader"
    enforce_at = src.index("_NX_MEM_HARDENING = _nx_mem_harden()")
    fork_at = src.index("_NX_FORK_GUARD = _nx_fork_guard()")
    first_decode = _first_plaintext_invocation(src)
    assert enforce_at < fork_at, \
        "fork-guard at %d does not follow enforcement at %d -- the child " \
        "would inherit nothing" % (fork_at, enforce_at)
    assert fork_at < first_decode, \
        "fork-guard at %d does not precede plaintext decode at %d -- " \
        "plaintext would exist in the stage-0 process" % (fork_at, first_decode)


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="PR_GET_DUMPABLE and /proc/pid/mem are Linux-only")
def test_fork_guard_child_is_born_non_dumpable(tmp_path):
    """The process that will hold plaintext refuses memory opens from birth.

    This is the mechanism the mitigation relies on, verified directly:
    fork() inherits dumpability (measured 2026-12-01: PR_GET_DUMPABLE == 0
    in the child's first instructions), so no /proc/<pid>/mem fd can ever be
    opened on it -- not even by the parent, not even at time zero.
    """
    if not hasattr(os, "fork"):
        pytest.skip("POSIX fork required")
    from obfuscator.memguard import emit_snippet, emit_fork_guard
    probe = tmp_path / "childpid.txt"
    prog = (emit_snippet(native_enforced=False) + "\n" + emit_fork_guard()
            + "\nimport os, time\n"
            + "with open(%r, 'w') as fh: fh.write(str(os.getpid()))\n" % str(probe)
            + "time.sleep(2.0)\n")
    script = tmp_path / "fgchild.py"
    script.write_text(prog)
    proc = subprocess.Popen([sys.executable, str(script)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 5
        child_pid = None
        while time.time() < deadline:
            # Existence is not readiness: the child creates the file at
            # open() and the write/close lands afterwards, so polling
            # exists() alone can read an empty or partial file (the
            # round-13 Nixon-lane failure read exactly '' and died in
            # int()).  Poll until the content parses.
            try:
                text = probe.read_text().strip() if probe.exists() else ""
            except OSError:
                text = ""
            if text:
                try:
                    child_pid = int(text)
                    break
                except ValueError:
                    pass
            time.sleep(0.01)
        assert child_pid, "fork child never reported its pid"
        with pytest.raises(PermissionError):
            fd = os.open("/proc/%d/mem" % child_pid, os.O_RDONLY)
            os.close(fd)
    finally:
        proc.kill()
        proc.wait()


def test_fork_child_inherits_verified_zero_core_limit(tmp_path):
    """RLIMIT_CORE=0 is an inherited rlimit, but inheritance is now measured."""
    if not hasattr(os, "fork"):
        pytest.skip("POSIX fork required")
    import importlib.util
    if importlib.util.find_spec("resource") is None:
        pytest.skip("resource module required")
    from obfuscator.memguard import emit_snippet, emit_fork_guard
    probe = tmp_path / "corelimit.txt"
    prog = (emit_snippet(native_enforced=False) + "\n" + emit_fork_guard()
            + "\nimport resource\n"
            + "with open(%r, 'w') as fh: fh.write(str(resource.getrlimit(resource.RLIMIT_CORE)[0]))\n" % str(probe))
    script = tmp_path / "fg_core.py"
    script.write_text(prog)
    result = subprocess.run([sys.executable, str(script)],
                            capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr[-400:]
    assert probe.read_text().strip() == "0"


def test_fork_guard_preserves_exit_semantics(tmp_path):
    """Exit codes and signal deaths must survive the parent-wait wrapper."""
    if not hasattr(os, "fork"):
        pytest.skip("POSIX fork required")
    from obfuscator.memguard import emit_snippet, emit_fork_guard
    head = emit_snippet(native_enforced=False) + "\n" + emit_fork_guard() + "\n"
    cases = {
        "exit0": ("import sys; sys.exit(0)\n", 0),
        "exit42": ("import sys; sys.exit(42)\n", 42),
        "exit137": ("import os; os._exit(137)\n", 137),
    }
    for name, (body, want) in cases.items():
        script = tmp_path / ("fg_%s.py" % name)
        script.write_text(head + body)
        result = subprocess.run([sys.executable, str(script)],
                                capture_output=True, timeout=15)
        assert result.returncode == want, \
            "%s: got rc=%d want %d" % (name, result.returncode, want)
