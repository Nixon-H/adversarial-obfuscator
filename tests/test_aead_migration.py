"""Regression tests for the migration to AEAD-only ELF artifacts.

The legacy masked-keystream stub was not authenticated: known plaintext
exposed the keystream, and a one-bit ciphertext edit could execute corrupted
code.  These tests pin the migration boundary rather than the legacy format:
new artifacts are ChaCha20-Poly1305 artifacts, authentication happens before
plaintext use, sidecar keys are atomically published, and key material is
wiped before control reaches the payload.
"""

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from encrypt import encrypt as encmod
from encrypt import stub as stubmod
from encrypt.elf import ELFParser
from encrypt.encrypt import encrypt_binary, encrypt_binary_per_block

GCC = shutil.which("gcc")
NATIVE_X86_64 = sys.platform.startswith("linux") and os.uname().machine == "x86_64"
requires_gcc = pytest.mark.skipif(GCC is None, reason="gcc not available")
requires_native = pytest.mark.skipif(
    not NATIVE_X86_64, reason="encrypted ELF execution requires Linux x86-64"
)

PAYLOAD_CANARY = "AEAD-MIGRATION-CANARY"
PAYLOAD_RC = 42


def _compile_behavior_binary(tmp_path: Path) -> Path:
    source = tmp_path / "payload.c"
    source.write_text(
        '#include <stdio.h>\n'
        f'int main(void) {{ puts("{PAYLOAD_CANARY}"); return {PAYLOAD_RC}; }}\n'
    )
    binary = tmp_path / "payload"
    subprocess.run(
        [GCC, "-O0", "-no-pie", "-o", str(binary), str(source)],
        check=True,
        capture_output=True,
    )
    return binary


def _encrypt_behavior_binary(tmp_path: Path, name="payload.enc", rodata=False):
    binary = _compile_behavior_binary(tmp_path)
    output = tmp_path / name
    result = encrypt_binary(
        str(binary), str(output), block_size=64, encrypt_rodata=rodata
    )
    return binary, output, result


def _run(path: Path) -> subprocess.CompletedProcess:
    os.chmod(path, 0o755)
    return subprocess.run(
        [str(path)], capture_output=True, text=True, timeout=15
    )


def _write_tampered_copy(output: Path, offset: int, name: str) -> Path:
    data = bytearray(output.read_bytes())
    data[offset] ^= 0x01
    tampered = output.with_name(name)
    tampered.write_bytes(bytes(data))
    tampered.chmod(0o755)
    return tampered


@requires_gcc
@requires_native
def test_default_bulk_encryption_produces_an_aead_artifact_without_embedded_key(tmp_path):
    _binary, output, result = _encrypt_behavior_binary(tmp_path)

    key_path = Path(result["key_file"])
    key = key_path.read_bytes()
    artifact = output.read_bytes()

    assert result["confidentiality"].startswith("ChaCha20-Poly1305")
    assert stubmod.STUB_MAGIC in artifact
    assert len(key) == 32
    assert key not in artifact
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600


@requires_gcc
@requires_native
def test_default_bulk_encrypted_elf_round_trips_and_executes_correctly(tmp_path):
    _binary, output, _result = _encrypt_behavior_binary(tmp_path)

    run = _run(output)

    assert run.returncode == PAYLOAD_RC, run.stderr[-400:]
    assert PAYLOAD_CANARY in run.stdout


@requires_gcc
@requires_native
def test_text_ciphertext_bit_flip_fails_before_payload_execution(tmp_path):
    _binary, output, _result = _encrypt_behavior_binary(tmp_path)
    control = _run(output)
    assert control.returncode == PAYLOAD_RC

    elf = ELFParser(output.read_bytes())
    _idx, text = elf.get_text_section()
    tampered = _write_tampered_copy(output, text["offset"], "payload.text-tampered")

    run = _run(tampered)

    assert run.returncode == 6
    assert PAYLOAD_CANARY not in run.stdout
    assert PAYLOAD_CANARY not in run.stderr


@requires_gcc
@requires_native
@pytest.mark.parametrize(
    "field,relative_offset",
    [
        ("header", 0),
        ("nonce", 64),
        ("tag", 64 + 12),
    ],
)
def test_authenticated_metadata_bit_flip_fails_before_payload_execution(
    tmp_path, field, relative_offset
):
    """AAD and tag bytes embedded with the stub are part of the trust boundary."""
    _binary, output, _result = _encrypt_behavior_binary(tmp_path)
    control = _run(output)
    assert control.returncode == PAYLOAD_RC

    artifact = output.read_bytes()
    header_offset = artifact.index(stubmod.STUB_MAGIC)
    tampered = _write_tampered_copy(
        output, header_offset + relative_offset, f"payload.{field}-tampered"
    )

    run = _run(tampered)

    assert run.returncode == 6
    assert PAYLOAD_CANARY not in run.stdout
    assert PAYLOAD_CANARY not in run.stderr


@requires_gcc
@requires_native
def test_rodata_ciphertext_bit_flip_fails_before_payload_execution(tmp_path):
    _binary, output, result = _encrypt_behavior_binary(
        tmp_path, rodata=True
    )
    assert result["rodata_encrypted"] is True
    control = _run(output)
    assert control.returncode == PAYLOAD_RC
    assert PAYLOAD_CANARY in control.stdout

    elf = ELFParser(output.read_bytes())
    rodata_sections = elf.get_rodata_sections()
    assert rodata_sections
    base = min((sec["addr"] for _idx, sec in rodata_sections))
    _idx, base_section = next(
        (idx, sec) for idx, sec in rodata_sections if sec["addr"] == base
    )
    tampered = _write_tampered_copy(
        output, base_section["offset"], "payload.rodata-tampered"
    )

    run = _run(tampered)

    assert run.returncode == 6
    assert PAYLOAD_CANARY not in run.stdout
    assert PAYLOAD_CANARY not in run.stderr


@requires_gcc
@requires_native
def test_wrong_sidecar_key_fails_closed_instead_of_decrypting(tmp_path):
    _binary, output, result = _encrypt_behavior_binary(tmp_path)
    key_path = Path(result["key_file"])
    key_path.write_bytes(os.urandom(32))

    run = _run(output)

    assert run.returncode == 6
    assert PAYLOAD_CANARY not in run.stdout


@requires_gcc
@requires_native
def test_missing_sidecar_key_fails_closed_instead_of_decrypting(tmp_path):
    _binary, output, result = _encrypt_behavior_binary(tmp_path)
    os.unlink(result["key_file"])

    run = _run(output)

    assert run.returncode == 1
    assert PAYLOAD_CANARY not in run.stdout


@requires_gcc
def test_per_block_mode_uses_authenticated_stubs_and_a_private_sidecar(tmp_path):
    binary = _compile_behavior_binary(tmp_path)
    output = tmp_path / "payload.per-block"

    result = encrypt_binary_per_block(str(binary), str(output), block_size=128)

    key_path = Path(result["key_file"])
    artifact = output.read_bytes()
    assert result["confidentiality"].startswith("ChaCha20-Poly1305")
    assert artifact.count(stubmod.STUB_MAGIC) == result["num_blocks"]
    assert key_path.read_bytes() not in artifact
    assert stat.S_IMODE(key_path.stat().st_mode) == 0o600


def test_legacy_masked_keystream_constructors_fail_closed_after_removal():
    """No production caller used the legacy generator, so migration removed it.

    Keeping the names as explicit errors is deliberate: an accidental legacy
    caller gets a migration failure instead of an unauthenticated artifact.
    """
    with pytest.raises(ValueError, match="legacy masked-keystream"):
        stubmod.make_stub_with_keystream(64, 0, b"\0" * 64)
    with pytest.raises(ValueError, match="legacy masked-keystream"):
        stubmod.make_stub_xor_decrypt(64, 0, keystream=b"\0" * 64)
    with pytest.raises(ValueError, match="legacy masked-keystream"):
        stubmod.stub_size(64, aead=False)


def test_atomic_key_write_never_exposes_partial_bytes_at_the_final_path(
    tmp_path, monkeypatch
):
    path = tmp_path / "artifact.key"
    key = os.urandom(32)
    real_write = os.write
    writes = 0

    def short_write(fd, data):
        nonlocal writes
        writes += 1
        # The final name must not exist while any part of the key is being
        # written to the same-directory temporary file.
        assert not path.exists()
        return real_write(fd, bytes(data)[:7])

    monkeypatch.setattr(encmod.os, "write", short_write)
    encmod._write_key_file(str(path), key)

    assert writes == 5  # ceil(32 key bytes / 7-byte short writes)
    assert path.read_bytes() == key
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".artifact.key.tmp-*"))


def test_atomic_key_write_failure_leaves_no_final_or_temporary_key(
    tmp_path, monkeypatch
):
    path = tmp_path / "artifact.key"
    key = os.urandom(32)

    def fail_link(_src, _dst):
        raise OSError("injected publish failure")

    monkeypatch.setattr(encmod.os, "link", fail_link)
    with pytest.raises(OSError, match="injected publish failure"):
        encmod._write_key_file(str(path), key)

    assert not path.exists()
    assert not list(tmp_path.glob(".artifact.key.tmp-*"))


_SCANNER_SOURCE = r"""
.intel_syntax noprefix
.text
.globl _start
_start:
  mov rdx, rsp
  # Lower rsp before touching stale frames so demand-paged stack growth is
  # legal; reading far below rsp without doing so can probe an unmapped gap.
  sub rsp, 16384
  mov rsi, rsp
scan:
  cmp rsi, rdx
  jae clean
  xor ecx, ecx
check:
  cmp byte ptr [rsi + rcx], 0xa5
  jne next
  inc ecx
  cmp ecx, 32
  jb check
  mov edi, 77
  jmp quit
next:
  inc rsi
  jmp scan
clean:
  xor edi, edi
quit:
  mov eax, 60
  syscall
"""


@requires_gcc
@requires_native
def test_runtime_key_is_not_recoverable_from_stack_after_payload_entry(
    tmp_path, monkeypatch
):
    """Execute a payload that scans its stack for the exact test key pattern.

    The payload is a static `_start` binary.  It exits 77 if it finds 32
    consecutive 0xA5 bytes below the original entry stack pointer; the correct
    AEAD stub wipes its own key buffer plus helper-frame key/keystream copies,
    so a clean run exits 0.  The test key is never printed or embedded in the
    encrypted artifact.
    """
    source = tmp_path / "scanner.s"
    source.write_text(_SCANNER_SOURCE)
    scanner = tmp_path / "scanner"
    subprocess.run(
        [GCC, "-nostdlib", "-static", "-o", str(scanner), str(source)],
        check=True,
        capture_output=True,
    )
    control = subprocess.run([str(scanner)], capture_output=True, timeout=10)
    assert control.returncode == 0

    monkeypatch.setenv("NIXON_ENC_RUNTIME_KEY", (b"\xA5" * 32).hex())
    output = tmp_path / "scanner.enc"
    encrypt_binary(str(scanner), str(output), block_size=64)

    run = subprocess.run([str(output)], capture_output=True, timeout=15)
    assert run.returncode == 0, (
        "repeated test-key pattern remained recoverable in the payload stack"
    )
