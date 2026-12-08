"""Linux native-blob staging must never expose a filesystem plaintext artifact.

Regression coverage for the measured same-uid hardlink recovery of `_nx_*.so`:
the hybrid loader and the legacy packed native loader both stage ELF extensions
through memfd_create + /proc/self/fd/N on Linux, with no tempfile fallback.
"""
import base64
import os
import shutil
import subprocess
import sys
import sysconfig
import threading
import time
from importlib import machinery
import importlib.util

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from obfuscator.core.pipeline import generate_hybrid_loader_script  # noqa: E402
from obfuscator.core.sources import NATIVE_LOADER_SOURCE  # noqa: E402


PROBE_C = r'''
#include <Python.h>
#include <unistd.h>

static PyObject *probe_answer(PyObject *self, PyObject *args) {
    (void)self; (void)args;
    return PyLong_FromLong(4242);
}

static PyMethodDef probe_methods[] = {
    {"answer", probe_answer, METH_NOARGS, "probe answer"},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef probe_module = {
    PyModuleDef_HEAD_INIT, "payload", NULL, -1, probe_methods
};

PyMODINIT_FUNC PyInit_payload(void) {
    PyObject *mod = PyModule_Create(&probe_module);
    if (mod != NULL) {
        PySys_WriteStdout("MEMFD_PROBE_OK\n");
        usleep(400000);
    }
    return mod;
}

int nx_apply_protections(void) {
    return 3;
}
'''


def _compile_probe(tmp_path):
    compiler = shutil.which("gcc") or shutil.which("cc")
    if compiler is None:
        pytest.skip("gcc/cc unavailable")
    src = tmp_path / "memfd_probe.c"
    so = tmp_path / "memfd_probe.so"
    src.write_text(PROBE_C, encoding="utf-8")
    inc = sysconfig.get_paths()["include"]
    proc = subprocess.run(
        [compiler, "-shared", "-fPIC", "-O2", "-I", inc,
         "-o", str(so), str(src)],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        pytest.skip("host cannot build the CPython probe extension: " + proc.stderr[-300:])
    return so.read_bytes()


def _loader_with_native_blob(blob):
    blobs = {"windows": "", "linux": base64.b64encode(blob).decode("ascii"),
             "darwin": "", "android": ""}
    src, packed, _fallback = generate_hybrid_loader_script(
        blobs, b"", "11" * 32, native_only=True,
        identity_gate=False, self_check=False, section_split=True)
    # build_project performs this substitution after generation; direct callers
    # must do the same to produce an executable artefact.
    for quote in ('"', "'"):
        src = src.replace(quote + "__NATIVE_BLOBS_PLACEHOLDER__" + quote,
                          repr(packed))
    assert "NATIVE_BLOBS_PLACEHOLDER" not in src
    return src


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux memfd test")
def test_proc_self_fd_memfd_loads_ctypes_and_extension_module(tmp_path):
    """The two loaders used by the artefact both accept /proc/self/fd/N."""
    blob = _compile_probe(tmp_path)
    fd = os.memfd_create("nx-test", getattr(os, "MFD_CLOEXEC", 0))
    try:
        view = memoryview(blob)
        written = 0
        while written < len(blob):
            written += os.write(fd, view[written:])
        os.lseek(fd, 0, os.SEEK_SET)
        path = "/proc/self/fd/%d" % (fd,)
        assert os.readlink(path).startswith("/memfd:nx-test")

        import ctypes
        lib = ctypes.CDLL(path)
        assert int(lib.nx_apply_protections()) == 3

        loader = machinery.ExtensionFileLoader("payload", path)
        spec = importlib.util.spec_from_file_location(
            "payload", path, loader=loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.answer() == 4242
    finally:
        os.close(fd)


def test_hybrid_loader_linux_branch_is_memfd_and_fail_closed():
    src, _blobs, _fallback = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": "", "android": ""},
        b"", "11" * 32, identity_gate=False, self_check=False,
        section_split=True)
    compile(src, "<generated-loader>", "exec")
    assert 'os.memfd_create(' in src
    assert 'path = "/proc/self/fd/%d" % (fd,)' in src
    assert 'if "linux" in system:' in src
    linux_at = src.index('if "linux" in system:')
    tempfile_at = src.index('tempfile.mkstemp(suffix=ext, prefix="_nx_")')
    assert linux_at < tempfile_at, "the Linux branch must not use the tempfile path"
    err_at = src.index('except Exception as _nx_memfd_err:')
    else_at = src.index('        else:', err_at)
    failure_block = src[err_at:else_at]
    assert "return None" in failure_block
    assert "_exec_fallback" not in failure_block
    assert "tempfile" not in failure_block, (
        "memfd failure must fail closed, not recreate the plaintext tempfile")


def test_legacy_packed_elf_loader_uses_memfd_not_tempfile():
    start = NATIVE_LOADER_SOURCE.index("def {METHOD_LOAD_ELF}(data):")
    end = NATIVE_LOADER_SOURCE.index("def {METHOD_LOAD_PE}(data):", start)
    method = NATIVE_LOADER_SOURCE[start:end]
    assert "memfd_create" in method
    assert "/proc/self/fd/%d" in method
    assert "ExtensionFileLoader" in method
    assert "mkstemp" not in method
    assert "unlink(path)" not in method


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux memfd test")
def test_generated_native_only_loader_leaves_no_filesystem_blob_for_hardlink_attack(tmp_path):
    """Executable regression: valid native execution while a watcher hardlinks.

    The watcher scans the controlled TMPDIR at 500us intervals and hardlinks
    every `_nx_*`/`.so` candidate it can see.  The probe module sleeps inside
    module init, so a tempfile implementation has a wide exposure window.  A
    successful native run plus zero observations proves both halves: the module
    really loaded, and no filesystem plaintext artifact ever existed.
    """
    blob = _compile_probe(tmp_path)
    artefact = tmp_path / "artifact_probe.py"
    artefact.write_text(_loader_with_native_blob(blob), encoding="utf-8")
    watch = tmp_path / "watch-tmp"
    home = tmp_path / "home"
    captures = tmp_path / "captures"
    for path in (watch, home, captures):
        path.mkdir()

    events = []
    stop = threading.Event()

    def poll():
        seen = set()
        start = time.monotonic()
        while time.monotonic() - start < 10 and not stop.is_set():
            try:
                entries = list(os.scandir(watch))
            except FileNotFoundError:
                entries = []
            for entry in entries:
                if entry.name in seen:
                    continue
                if not (entry.name.startswith("_nx_") or entry.name.endswith(".so")):
                    continue
                seen.add(entry.name)
                record = {"name": entry.name, "t": round(time.monotonic() - start, 6)}
                try:
                    os.link(entry.path, captures / ("HL_" + entry.name))
                    record["hardlinked"] = True
                except OSError as exc:
                    record["hardlinked"] = False
                    record["error"] = str(exc)
                events.append(record)
            time.sleep(0.0005)

    thread = threading.Thread(target=poll, daemon=True)
    thread.start()
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home), "TMPDIR": str(watch),
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "NIXON_LOG_REDIRECT": "0", "NIXON_TRACEBACKS": "1",
    }
    proc = subprocess.run([sys.executable, str(artefact)], cwd=str(home), env=env,
                          capture_output=True, text=True, timeout=30)
    stop.set()
    thread.join(timeout=2)

    assert proc.returncode == 0, proc.stderr[-1000:]
    assert "MEMFD_PROBE_OK" in proc.stdout
    assert events == [], "hardlink watcher observed filesystem blob artifacts: %r" % events
    assert list(captures.iterdir()) == []
    assert list(watch.iterdir()) == []

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux memfd test")
def test_memfd_unavailable_fails_closed_without_tempfile_fallback(tmp_path):
    """Deleting os.memfd_create before interpreter startup must not re-open the hole."""
    blob = _compile_probe(tmp_path)
    artefact = tmp_path / "artifact_no_memfd.py"
    artefact.write_text(_loader_with_native_blob(blob), encoding="utf-8")
    site = tmp_path / "site"
    watch = tmp_path / "watch-no-memfd"
    home = tmp_path / "home-no-memfd"
    for path in (site, watch, home):
        path.mkdir()
    # A startup-file deletion is correctly blocked by the artefact's
    # interpreter-integrity gate, so use an ordinary wrapper process instead.
    wrapper = site / "without_memfd.py"
    wrapper.write_text(
        "import os, runpy, sys\n"
        "if hasattr(os, 'memfd_create'):\n"
        "    delattr(os, 'memfd_create')\n"
        "target = sys.argv[1]\n"
        "sys.argv = [target]\n"
        "runpy.run_path(target, run_name='__main__')\n",
        encoding="utf-8")
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home), "TMPDIR": str(watch),
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "NIXON_LOG_REDIRECT": "0", "NIXON_TRACEBACKS": "1",
    }
    proc = subprocess.run([sys.executable, str(wrapper), str(artefact)], cwd=str(home), env=env,
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 78
    assert "native-only artefact" in proc.stderr
    assert "memfd staging failed" in proc.stderr
    assert "MEMFD_PROBE_OK" not in proc.stdout
    assert list(watch.iterdir()) == []

