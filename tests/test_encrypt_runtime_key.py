"""Runtime-key behavior for AEAD encrypted ELF artifacts.

This file previously pinned the legacy masked-keystream sidecar scheme.  That
scheme was removed in the AEAD migration because it was not authenticated.
The replacement contract tested here is narrower and stronger: the sidecar is
exactly 32 bytes, mode 0600, never embedded in the artifact, and a missing or
wrong key fails closed before plaintext executes.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from encrypt.encrypt import encrypt_binary

GCC = shutil.which("gcc")
pytestmark = pytest.mark.skipif(GCC is None, reason="gcc not available")


def _compile_exit_binary(tmp_path: Path) -> Path:
    source = tmp_path / "exit42.c"
    source.write_text("int main(void) { return 42; }\n")
    binary = tmp_path / "exit42"
    subprocess.run(
        [GCC, "-O0", "-o", str(binary), str(source)],
        check=True,
        capture_output=True,
    )
    return binary


def _encrypt_exit_binary(tmp_path: Path, monkeypatch=None, key: bytes | None = None):
    if key is not None:
        monkeypatch.setenv("NIXON_ENC_RUNTIME_KEY", key.hex())
    binary = _compile_exit_binary(tmp_path)
    output = tmp_path / "exit42.enc"
    result = encrypt_binary(str(binary), str(output), block_size=64)
    return output, result


def _run(path: Path) -> subprocess.CompletedProcess:
    os.chmod(path, 0o755)
    return subprocess.run([str(path)], capture_output=True, timeout=15)


def test_generated_runtime_key_is_exact_private_and_not_embedded(tmp_path):
    output, result = _encrypt_exit_binary(tmp_path)

    key_path = Path(result["key_file"])
    key = key_path.read_bytes()
    assert len(key) == 32
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600
    assert key not in output.read_bytes()
    assert _run(output).returncode == 42


def test_environment_runtime_key_is_copied_to_the_sidecar_but_not_embedded(
    tmp_path, monkeypatch
):
    key = bytes((i * 17 + 3) & 0xFF for i in range(32))
    output, result = _encrypt_exit_binary(tmp_path, monkeypatch, key)

    assert Path(result["key_file"]).read_bytes() == key
    assert key not in output.read_bytes()
    assert _run(output).returncode == 42


def test_missing_runtime_key_fails_closed(tmp_path):
    output, result = _encrypt_exit_binary(tmp_path)
    os.unlink(result["key_file"])

    assert _run(output).returncode == 1


def test_wrong_runtime_key_fails_closed(tmp_path):
    output, result = _encrypt_exit_binary(tmp_path)
    Path(result["key_file"]).write_bytes(os.urandom(32))

    assert _run(output).returncode not in (0, 42)


def test_write_key_file_survives_hosts_without_fchmod(tmp_path, monkeypatch):
    """Windows has no os.fchmod -- the call is POSIX-only.

    The encrypt stage crashed at ``os.fchmod(fd, 0o600)`` on every Windows
    native-chain lane (CI matrix evidence 2026-12-13: --build-id, --watermark,
    --seed, --diagnostic, --optimize red on all five Windows Pythons while
    ubuntu stayed green).  The write must fall back to path-based chmod the
    way the pipeline's secret-write helper already does.
    """
    import encrypt.encrypt as enc

    real_fchmod = getattr(os, "fchmod", None)

    def _no_fchmod(fd, mode):
        raise AttributeError("module 'os' has no attribute 'fchmod'")

    monkeypatch.setattr(os, "fchmod", _no_fchmod, raising=False)
    key = bytes(range(32))
    target = tmp_path / "sidecar.key"
    enc._write_key_file(str(target), key)
    assert target.read_bytes() == key
    if real_fchmod is not None and os.name == "posix":
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o600
