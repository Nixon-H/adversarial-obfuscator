"""Structural guards for the loader/runtime fixes from the 2026-11-08 audit.

These pin the code SHAPES that carry the fixes, the same way
test_item_fixes.py pins the JIT hooks: if a refactor removes the payload's
exit-code propagation, the loader runtime bound, the SIMD-VM fail-loud
behaviour, or the UPX archive pin, these tests fail even though nothing
else in the suite can see it.
"""
import io
import os
import sys
import tarfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _utils_source():
    with open(os.path.join(REPO, "obfuscator", "core", "utils.py"),
              encoding="utf-8") as f:
        return f.read()


def _window(src, needle, span=300):
    i = src.index(needle)
    return src[i:i + span]


# ── Emitted loaders: payload exit codes and runtime are no longer swallowed ──

def test_tar_loader_propagates_payload_status(tmp_path):
    from obfuscator.core.utils import generate_tar_loader_script
    tar_path = tmp_path / "payload.tar.xz"
    with tarfile.open(tar_path, "w:xz") as tar:
        payload = tmp_path / "inner.bin"
        payload.write_bytes(b"0" * 16)
        tar.add(str(payload), arcname="inner.bin")
    script = generate_tar_loader_script(str(tar_path))[0]
    assert "timeout=3600" in script, "tar loader runs the payload unbounded"
    assert "sys.exit(_rc)" in script, "tar loader swallows the payload's status"
    # folded from the removed Nuitka packer test: loader failures must
    # be announced on stderr, never silent again
    assert "except SystemExit" in script, "SystemExit must not be re-caught"
    assert "os.remove(tmp_path)" in script, (
        "the loader's temp archive copy is left behind")


def test_both_loader_sites_are_guarded():
    """Both surviving loader sites carry the status/runtime guards.

    Two loader shapes exist after the Nuitka removal (its universal packer
    went with it):

    * the tar/xz loader (utils.py) runs the extracted native payload as a
      SUBPROCESS -- so it must bound the runtime (timeout=3600) and
      propagate the exit code (sys.exit(_rc));
    * the zip layer (sources.py ZIP_LOADER_TEMPLATE) runs the payload
      IN-PROCESS via runpy -- a subprocess timeout is meaningless there,
      and the guard is that SystemExit is NOT swallowed by the broad
      error handler (SystemExit is BaseException; the handler catches
      Exception).
    """
    src = _utils_source()
    assert src.count("subprocess.call([tmp_path] + sys.argv[1:], timeout=3600)")
    assert "sys.exit(_rc)" in src

    from obfuscator.core.sources import ZIP_LOADER_TEMPLATE
    assert "runpy.run_path" in ZIP_LOADER_TEMPLATE
    assert "except Exception as e:" in ZIP_LOADER_TEMPLATE
    assert "except BaseException" not in ZIP_LOADER_TEMPLATE, (
        "the zip layer must not swallow the payload's SystemExit")


# ── build.py: a broken native VM fails the build instead of shipping green ──

def test_simd_vm_build_fails_loud_and_bounds_its_test_run():
    with open(os.path.join(REPO, "scripts", "build.py"), encoding="utf-8") as f:
        src = f.read()
    for marker in ("SIMD-VM tests FAILED", "SIMD-VM compilation failed"):
        block = _window(src, marker)
        assert "sys.exit(1)" in block, (
            "%s logged without failing the build" % marker)
    assert "timeout=120" in src, "SIMD-VM test binary runs unbounded"


# ── UPX download: the archive is hash-checked before it becomes code ────────

_UPX_BODY = b"not really upx"


def _valid_upx_archive_bytes():
    """A syntactically valid linux tar.xz carrying an executable-shaped upx file."""
    out = io.BytesIO()
    payload = b"#!/bin/sh\n# test double: presence, not compressor behavior\nexit 0\n"
    with tarfile.open(fileobj=out, mode="w:xz") as tar:
        info = tarfile.TarInfo("upx-4.2.2-amd64_linux/upx")
        info.size = len(payload)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(payload))
    return out.getvalue()


def _plant_upx_archive(monkeypatch, pin, body=_UPX_BODY):
    import hashlib
    import shutil
    import urllib.request
    import obfuscator.core.utils as utils
    # A machine with a system upx would return before ever reaching the
    # download branch; force the branch these tests exist for.
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    # Register PATH with monkeypatch before ensure_upx_installed prepends the
    # extracted tools directory; otherwise the test would mutate process state.
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    # LA-1337: plant in a monkeypatched tools dir, not the source checkout
    import tempfile
    tools = tempfile.mkdtemp(prefix="upx_tools_")
    monkeypatch.setattr(utils, "_upx_tools_dir", lambda: tools)
    os.makedirs(tools, exist_ok=True)
    archive = os.path.join(tools, "upx-4.2.2-amd64_linux.tar.xz")
    with open(archive, "wb") as f:
        f.write(body)
    digest = hashlib.sha256(body).hexdigest()
    monkeypatch.setenv("NIXON_UPX_SHA256", pin)
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda url, path: None)
    return archive, digest


def test_upx_pin_mismatch_refuses_the_archive(monkeypatch):
    import obfuscator.core.utils as utils
    archive, _ = _plant_upx_archive(
        monkeypatch, pin="0" * 64, body=_valid_upx_archive_bytes())
    try:
        assert utils.ensure_upx_installed() is False
        assert not os.path.exists(archive), "refused archive was kept"
    finally:
        if os.path.exists(archive):
            os.remove(archive)


def test_upx_without_a_pin_prints_the_hash(monkeypatch, capsys):
    import obfuscator.core.utils as utils
    archive, digest = _plant_upx_archive(
        monkeypatch, pin="", body=_valid_upx_archive_bytes())
    try:
        utils.ensure_upx_installed()   # refusal happens before extraction
        out = capsys.readouterr().out
        assert digest in out, "unpinned download must print its hash to pin later"
    finally:
        if os.path.exists(archive):
            os.remove(archive)


def test_upx_pin_match_passes_the_hash_gate(monkeypatch, capsys):
    """A correctly pinned archive must reach extraction and installation.

    The negative mismatch test above uses the same valid archive shape.  Taken
    together the pair discriminates real verification from no verification:
    removing the gate accepts the mismatch and fails that test, while rejecting
    everything fails this positive control.
    """
    import hashlib
    import obfuscator.core.utils as utils
    body = _valid_upx_archive_bytes()
    digest = hashlib.sha256(body).hexdigest()
    archive, _ = _plant_upx_archive(monkeypatch, pin=digest, body=body)
    try:
        rc = utils.ensure_upx_installed()
        out = capsys.readouterr().out
        assert rc is True, "a correctly pinned valid archive was not accepted"
        assert "UPX downloaded and available at:" in out
        extracted = []
        for root, _dirs, files in os.walk(os.path.dirname(archive)):
            if "upx" in files:
                extracted.append(os.path.join(root, "upx"))
        assert extracted, "the accepted archive was never extracted"
        assert os.access(extracted[0], os.X_OK), (
            "the extracted upx payload was not made executable")
    finally:
        if os.path.exists(archive):
            os.remove(archive)
