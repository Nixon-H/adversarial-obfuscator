"""Launcher-tracer detection: ptrace present at launch is fatal before keys."""
import os
import shutil
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from obfuscator.core.pipeline import generate_hybrid_loader_script  # noqa: E402
from obfuscator.launchguard import emit_snippet  # noqa: E402


def _loader_text():
    src, _blobs, _fallback = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": "", "android": ""},
        b"", "11" * 32, identity_gate=False, self_check=False,
        section_split=True)
    for quote in ('"', "'"):
        src = src.replace(quote + "__NATIVE_BLOBS_PLACEHOLDER__" + quote,
                          repr({"windows": "", "linux": "", "darwin": "", "android": ""}))
    return src


def test_launch_tracer_check_is_first_bootstrap_gate_and_before_key_material():
    src = _loader_text()
    tracer_at = src.index("_NX_LAUNCH_TRACER_CLEAN = _nx_launch_tracer_check()")
    memguard_at = src.index("_NX_MEM_HARDENING = _nx_mem_harden()")
    fork_at = src.index("_NX_FORK_GUARD = _nx_fork_guard()")
    key_at = src.index("BLOB_KEY = _nx_key_reconstruct()")
    licence_at = src.index("def _nx_licence_key")
    assert tracer_at < memguard_at < fork_at < licence_at < key_at


def test_fork_worker_rechecks_tracer_before_returning_to_payload_bootstrap():
    src = _loader_text()
    worker_verify = src.index("fork_guard child_dumpable=%s")
    recheck = src.index("_nx_fg_tracer_check()", worker_verify)
    key_at = src.index("BLOB_KEY = _nx_key_reconstruct()")
    assert worker_verify < recheck < key_at


def test_launchguard_snippet_fails_closed_on_linux_proc_read_failure():
    snippet = emit_snippet()
    assert '"/proc/self/status"' in snippet
    assert "return -1" in snippet
    assert "_nx_lt_os._exit(137)" in snippet
    compile(snippet, "<launchguard>", "exec")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux strace/ptrace test")
@pytest.mark.skipif(shutil.which("strace") is None, reason="strace unavailable")
def test_generated_loader_under_strace_from_launch_fails_closed(tmp_path):
    artefact = tmp_path / "traced_loader.py"
    artefact.write_text(_loader_text(), encoding="utf-8")
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(tmp_path), "TMPDIR": str(tmp_path),
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "NIXON_LOG_REDIRECT": "0", "NIXON_TRACEBACKS": "1",
    }
    trace = tmp_path / "trace.log"
    proc = subprocess.run(
        ["strace", "-f", "-o", str(trace), sys.executable, str(artefact)],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 137
    assert proc.stdout == ""
    assert "traced launch refused" in proc.stderr
    assert trace.exists() and trace.stat().st_size > 0


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux strace/ptrace test")
@pytest.mark.skipif(shutil.which("strace") is None or shutil.which("gcc") is None,
                    reason="strace/gcc unavailable")
def test_native_blob_constructor_also_refuses_strace_launch(tmp_path):
    src = os.path.join(REPO, "native", "enforcement.c")
    blob = tmp_path / "enforcement_probe.so"
    build = subprocess.run(
        [shutil.which("gcc"), "-shared", "-fPIC", "-O2", "-o", str(blob), src],
        capture_output=True, text=True, timeout=60)
    assert build.returncode == 0, build.stderr
    probe = tmp_path / "load_blob.py"
    probe.write_text(
        "import ctypes\n"
        "ctypes.CDLL(%r)\n"
        "print('BLOB_LOADED')\n" % str(blob), encoding="utf-8")
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(tmp_path),
           "TMPDIR": str(tmp_path), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
    clean = subprocess.run([sys.executable, str(probe)], cwd=str(tmp_path), env=env,
                           capture_output=True, text=True, timeout=15)
    assert clean.returncode == 0 and "BLOB_LOADED" in clean.stdout
    traced = subprocess.run(["strace", "-f", "-o", str(tmp_path / "native.trace"),
                             sys.executable, str(probe)],
                            cwd=str(tmp_path), env=env, capture_output=True,
                            text=True, timeout=15)
    assert traced.returncode == 137
    assert "BLOB_LOADED" not in traced.stdout
    assert "traced launch refused" in traced.stderr
