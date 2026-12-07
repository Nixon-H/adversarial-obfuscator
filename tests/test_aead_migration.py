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


# LA-1395: the residue scanner audits every readable+writable mapping of the
# payload process in place -- the full stack mapping (both sides of the entry
# stack pointer), heap, bss and data -- rather than a single 16 KiB window
# below rsp.  It hunts runs of RUNLEN=8 consecutive 0xA5 bytes instead of one
# exact 32-byte blob, so fragmented partial copies (down to one spilled
# key-carrying qword) and endianness-preserving transformed copies (the
# ChaCha state matrix holds the repeated-byte key as the identical bytewise
# pattern 0xA5A5A5A5 in contiguous words) are both detected.  Random memory
# essentially never contains 8 consecutive identical high-entropy bytes
# (2^-64 per position), so any hit is decisive residue evidence.
#
# Honest scope limits, documented rather than silently implied away: material
# the decryption routine derives with no bytewise overlap with the raw key
# (keystream blocks, the Poly1305 one-time key in limb form) cannot be found
# by any byte-pattern scan, and pages the stub munmaps before payload entry
# are inaccessible to userspace scanning altogether.  Within those limits the
# scan is measured evidence over the entire writable userspace of the process
# rather than proof by assumption over one small window.
_SCANNER_C_SOURCE = r"""
typedef unsigned long u64;
typedef unsigned int u32;

#define RUNLEN 8

static long sys3(long n, long a, long b, long c) {
    long ret;
    __asm__ volatile("syscall" : "=a"(ret) : "a"(n), "D"(a), "S"(b), "d"(c)
                     : "rcx", "r11", "memory");
    return ret;
}

static char io_buf[65536];

static int hexval(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return 0;
}

static long read_proc(const char *path) {
    long fd = sys3(2, (long)path, 0, 0);
    if (fd < 0) return -1;
    long total = 0;
    for (;;) {
        long r = sys3(0, fd, (long)io_buf + total, (long)sizeof(io_buf) - total);
        if (r <= 0) break;
        total += r;
        if (total >= (long)sizeof(io_buf)) break;
    }
    sys3(3, fd, 0, 0);
    return total;
}

/* The positive-control plant is triggered by an exact argv[1] == "plant" so
 * one identical binary serves both control and measurement roles. */
static int plant_requested(void) {
    long n = read_proc("/proc/self/cmdline");
    if (n <= 0) return 0;
    long i = 0;
    while (i < n && io_buf[i] != 0) i++;
    if (i >= n - 1) return 0;
    i++;
    static const char want[] = "plant";
    long j = 0;
    while (want[j] != 0) {
        if (i + j >= n || io_buf[i + j] != want[j]) return 0;
        j++;
    }
    return (i + j < n && io_buf[i + j] == 0) || i + j == n;
}

void _start(void) {
    if (plant_requested()) {
        /* Key-shaped residue in stack memory, volatile so the compiler
         * cannot eliminate the writes. */
        volatile unsigned char frame_residue[32];
        for (int i = 0; i < 32; i++) frame_residue[i] = 0xA5;
        volatile unsigned char keep[32];
        for (int i = 0; i < 32; i++) keep[i] = frame_residue[i];
        (void)keep;
    }
    long total = read_proc("/proc/self/maps");
    if (total <= 0) sys3(60, 3, 0, 0);

    u64 found = 0;
    char *p = io_buf;
    char *end = io_buf + total;
    while (p < end && !found) {
        u64 start = 0, stop = 0;
        while (p < end && *p != '-') { start = start * 16 + (u64)hexval(*p); p++; }
        if (p >= end) break;
        p++;
        while (p < end && *p != ' ') { stop = stop * 16 + (u64)hexval(*p); p++; }
        if (p >= end) break;
        p++;
        if (p + 4 > end) break;
        char perm_r = p[0], perm_w = p[1];
        p += 4;
        while (p < end && *p != '\n') p++;
        if (p < end) p++;
        if (perm_r != 'r' || perm_w != 'w' || start >= stop) continue;
        volatile unsigned char *mem = (volatile unsigned char *)start;
        u64 len = stop - start;
        u32 run = 0;
        for (u64 i = 0; i < len; i++) {
            if (mem[i] == 0xA5) {
                run++;
                if (run >= RUNLEN) { found = 1; break; }
            } else {
                run = 0;
            }
        }
    }
    if (found) {
        static const char msg[] = "KEY-RESIDUE-FOUND\n";
        sys3(1, 1, (long)msg, sizeof(msg) - 1);
        sys3(60, 77, 0, 0);
    }
    sys3(60, 0, 0, 0);
}
"""


def _build_scanner(tmp_path: Path) -> Path:
    source = tmp_path / "scanner.c"
    source.write_text(_SCANNER_C_SOURCE)
    scanner = tmp_path / "scanner"
    subprocess.run(
        [GCC, "-O2", "-nostdlib", "-static", "-fno-stack-protector",
         "-fno-builtin", "-o", str(scanner), str(source)],
        check=True,
        capture_output=True,
    )
    return scanner


@requires_gcc
@requires_native
def test_runtime_key_scanner_positive_and_negative_controls(tmp_path):
    """The scanner must detect planted key-shaped residue and not self-trip.

    Without these controls a scan that examines nothing -- a broken maps
    parser, a wrong address space, a vacuous loop -- would pass the hygiene
    test vacuously.  The plant is key-shaped stack memory inside the scanner
    process itself, proving both detection efficacy and stack coverage.
    """
    scanner = _build_scanner(tmp_path)

    negative = subprocess.run([str(scanner)], capture_output=True, timeout=15)
    assert negative.returncode == 0, negative.stdout
    assert b"KEY-RESIDUE-FOUND" not in negative.stdout

    positive = subprocess.run(
        [str(scanner), "plant"], capture_output=True, timeout=15
    )
    assert positive.returncode == 77
    assert b"KEY-RESIDUE-FOUND" in positive.stdout


@requires_gcc
@requires_native
def test_runtime_key_is_not_recoverable_from_writable_memory_after_payload_entry(
    tmp_path, monkeypatch
):
    """Scan every writable mapping of the payload process for key residue.

    The repeated 0xA5 test key is transformation-invariant for the
    endianness-preserving copies the decryption routine creates (raw key
    buffers, ChaCha state words), and the 8-byte run threshold catches
    fragmented partial copies; the scan covers the entire stack mapping above
    and below the entry stack pointer plus the heap/bss/data mappings the
    in-process stub shared with the payload.  Two live-fire controls inside
    the encrypted artifact itself pin that the scan is not vacuous: the
    planted variant must exit 77 while the unplanted variant must exit 0.
    """
    scanner = _build_scanner(tmp_path)

    monkeypatch.setenv("NIXON_ENC_RUNTIME_KEY", (b"\xA5" * 32).hex())
    output = tmp_path / "scanner.enc"
    encrypt_binary(str(scanner), str(output), block_size=64)
    os.chmod(output, 0o755)

    planted = subprocess.run(
        [str(output), "plant"], capture_output=True, timeout=15
    )
    assert planted.returncode == 77, (
        "in-artifact scan failed to detect planted key-shaped residue; the "
        "hygiene measurement would be vacuous"
    )
    assert b"KEY-RESIDUE-FOUND" in planted.stdout

    run = subprocess.run([str(output)], capture_output=True, timeout=15)
    assert run.returncode == 0, (
        "test-key residue remained recoverable in writable memory after "
        "payload entry"
    )
    assert b"KEY-RESIDUE-FOUND" not in run.stdout
