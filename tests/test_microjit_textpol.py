"""End-to-end tests for artifact-path polymorphic .text rewriting (X6).

The transforms are boundary- and length-preserving per-instruction
re-encodings applied to .text plaintext before AEAD sealing.  These tests
prove the load-bearing properties:

* encrypted artifacts execute with identical behaviour to the original
  binary across many seeds (differential proof);
* different seeds produce different .text plaintext (diversity proof);
* identical seeds produce identical plaintext (reproducibility proof);
* coverage on typical compiler output is honestly nonzero;
* hard-to-transform input fails closed: untransformable bytes pass
  through, artifacts still build and run;
* load-bearing CET/encoding invariants hold (endbr64 is never touched).
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from encrypt import chacha20poly1305 as aead
from encrypt import encrypt as encmod
from encrypt.elf import ELFParser
from encrypt.encrypt import encrypt_binary
from irgen.microjit import (
    _decode_x86_instruction,
    rewrite_text_section,
)

GCC = shutil.which("gcc")
NATIVE_X86_64 = sys.platform.startswith("linux") and os.uname().machine == "x86_64"
requires_gcc = pytest.mark.skipif(GCC is None, reason="gcc not available")
requires_native = pytest.mark.skipif(
    not NATIVE_X86_64, reason="encrypted ELF execution requires Linux x86-64"
)

PAYLOAD_C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }

static void shuffle(int *a, int n) {
    for (int i = n - 1; i > 0; i--) {
        int j = rand() % (i + 1);
        int t = a[i]; a[i] = a[j]; a[j] = t;
    }
}

static int classify(int x) {
    switch (x % 7) {
    case 0: return x * 2;
    case 1: return x + 100;
    case 2: return x ^ 0x55;
    case 3: return x - 33;
    case 4: return x * x;
    case 5: return x / 2 + 7;
    default: return -x;
    }
}

int main(int argc, char **argv) {
    int arr[32];
    srand(12345);
    for (int i = 0; i < 32; i++) arr[i] = fib(i % 12) + classify(i);
    shuffle(arr, 32);
    long sum = 0;
    for (int i = 0; i < 32; i++) sum += arr[i] * (argc > 1 ? atoi(argv[1]) : 3);
    printf("result=%ld canary=TEXTPOL-OK\n", sum);
    return (int)(sum & 0x3f);
}
'''


def _compile(tmp_path: Path, name="probe", flags=("-O2", "-no-pie")) -> Path:
    src = tmp_path / f"{name}.c"
    src.write_text(PAYLOAD_C)
    binary = tmp_path / name
    subprocess.run(
        [GCC, *flags, "-o", str(binary), str(src)],
        check=True, capture_output=True,
    )
    return binary


def _run(path: Path) -> subprocess.CompletedProcess:
    os.chmod(path, 0o755)
    return subprocess.run([str(path)], capture_output=True, timeout=15)


def _seal_capture(monkeypatch):
    """Capture the exact plaintext handed to the AEAD seal."""
    captured = {}
    real_seal = aead.seal

    def spy(key, nonce, plaintext, aad):
        captured["plaintext"] = bytes(plaintext)
        return real_seal(key, nonce, plaintext, aad)

    monkeypatch.setattr(encmod.aead, "seal", spy)
    return captured


def _text_plaintext(captured) -> bytes:
    return captured["plaintext"]


@requires_gcc
@requires_native
@pytest.mark.parametrize("flags", [("-O0", "-no-pie"), ("-O2", "-no-pie")])
def test_encrypted_artifact_executes_identically_across_seeds(tmp_path, flags):
    """Differential proof: original output == transformed output."""
    binary = _compile(tmp_path)
    control = _run(binary)
    assert control.returncode >= 0 and b"TEXTPOL-OK" in control.stdout

    for i in range(8):
        seed = bytes([i] * 32)
        output = tmp_path / f"probe.enc{i}"
        result = encrypt_binary(str(binary), str(output),
                                seed=seed, block_size=64)
        assert result["microjit"]["applied"] is True
        run = _run(output)
        assert run.returncode == control.returncode, run.stderr[-300:]
        assert run.stdout == control.stdout


@requires_gcc
@requires_native
def test_stripped_artifact_executes_identically(tmp_path):
    """The region model must not depend on symbols being present."""
    binary = _compile(tmp_path)
    stripped = tmp_path / "probe.stripped"
    shutil.copy(binary, stripped)
    subprocess.run(["strip", str(stripped)], check=True, capture_output=True)
    control = _run(binary)

    output = tmp_path / "probe.stripped.enc"
    result = encrypt_binary(str(stripped), str(output), block_size=64)
    assert result["microjit"]["applied"] is True
    run = _run(output)
    assert run.returncode == control.returncode
    assert run.stdout == control.stdout


@requires_gcc
def test_different_seeds_diversify_plaintext_and_same_seed_reproduces(
        tmp_path, monkeypatch):
    """Diversity proof + reproducibility proof on the sealed plaintext."""
    binary = _compile(tmp_path)
    texts = []
    for i in (1, 2):
        captured = _seal_capture(monkeypatch)
        encrypt_binary(str(binary), str(tmp_path / f"e{i}"),
                       seed=bytes([i] * 32), block_size=64)
        texts.append(_text_plaintext(captured))
    monkeypatch.undo()

    elf = ELFParser(binary.read_bytes())
    _idx, text_sec = elf.get_text_section()
    original_prefix = elf.section_data(text_sec)[:len(texts[0])]

    assert texts[0] != texts[1], "different seeds must diversify plaintext"
    assert texts[0] != original_prefix
    assert len(texts[0]) == len(original_prefix)

    captured = _seal_capture(monkeypatch)
    encrypt_binary(str(binary), str(tmp_path / "e1b"),
                   seed=bytes([1] * 32), block_size=64)
    assert _text_plaintext(captured) == texts[0], \
        "same build seed must reproduce the same transformed plaintext"


@requires_gcc
def test_coverage_is_nonzero_and_reported_honestly(tmp_path):
    """Typical -O2 compiler output must actually be transformed."""
    binary = _compile(tmp_path)
    output = tmp_path / "probe.enc"
    result = encrypt_binary(str(binary), str(output), block_size=64)
    report = result["microjit"]

    assert report["applied"] is True
    assert report["substituted_insns"] > 50
    assert report["byte_change_coverage"] > 0.08
    assert report["decoded_coverage"] > 0.9
    # Honest accounting: changed bytes never exceed the decoded span.
    assert report["bytes_changed"] <= report["decoded_bytes"]


@requires_gcc
def test_disable_microjit_seals_original_plaintext(tmp_path, monkeypatch):
    binary = _compile(tmp_path)
    captured = _seal_capture(monkeypatch)
    result = encrypt_binary(str(binary), str(tmp_path / "plain"),
                            block_size=64, enable_microjit=False)
    elf = ELFParser(binary.read_bytes())
    _idx, text_sec = elf.get_text_section()
    original = elf.section_data(text_sec)
    assert result["microjit"]["applied"] is False
    assert _text_plaintext(captured)[:len(original)] == original


@requires_native
def test_rewrite_engine_is_length_preserving_and_seed_deterministic(tmp_path):
    blob = bytes(range(1, 254)) * 3
    out1, rep1 = rewrite_text_section(blob, 7)
    out2, _rep2 = rewrite_text_section(blob, 7)
    assert len(out1) == len(blob)
    assert out1 == out2


def test_rewrite_fails_closed_on_undecodable_bytes():
    """Random data must pass through unchanged, never corrupted."""
    blob = b"\xc5\xf8\x77\x62\xc4\xc5" * 4 + b"\xff\xff\xff\xff"
    out, report = rewrite_text_section(blob, 3)
    assert len(out) == len(blob)
    assert report["substituted_insns"] == 0
    assert report["bytes_changed"] == 0


def test_endbr64_is_never_substituted():
    """endbr64 carries CET IBT semantics; rewriting it as a NOP breaks IBT."""
    code = (b"\xf3\x0f\x1e\xfa"      # endbr64
            b"\x48\x89\xd8"          # mov rax, rbx
            b"\xc3")                 # ret
    for seed in range(32):
        out, _rep = rewrite_text_section(code, seed)
        assert out[:4] == b"\xf3\x0f\x1e\xfa"


def test_embedded_pointer_table_is_carved_not_rewritten():
    """Data carved out of .text must pass through unchanged.

    A synthetic jump table following an indirect jump is the canonical
    embedded-data hazard; the carver must keep it byte-identical.
    """
    base = 0x401000
    # jmp *%rax ; padding ; then a run of absolute pointers into the image.
    table = b"".join(
        (base + 0x40 + 8 * i).to_bytes(8, "little") for i in range(4)
    )
    code = (b"\xff\xe0" + b"\x90" * 14 + table + b"\xc3")
    out, report = rewrite_text_section(
        code, 5, text_addr=base, load_range=(0x400000, 0x500000))
    table_at = 16
    assert out[table_at:table_at + len(table)] == table
    assert report["carved_data_bytes"] >= len(table)


@requires_gcc
@requires_native
def test_direct_transformed_binary_executes_identically(tmp_path):
    """The transform alone (no encryption) preserves program behaviour."""
    binary = _compile(tmp_path)
    control = _run(binary)
    for seed in range(6):
        elf = ELFParser(binary.read_bytes())
        _idx, text_sec = elf.get_text_section()
        td = elf.section_data(text_sec)
        new_td, rep = rewrite_text_section(
            td, seed, anchors=elf.get_text_anchors(text_sec),
            text_addr=text_sec["addr"],
            load_range=elf.load_vaddr_range())
        elf.replace_text(new_td, add_stub_size=0)
        out = tmp_path / f"probe.direct{seed}"
        elf.save(str(out), mode=0o755)
        run = _run(out)
        assert run.returncode == control.returncode
        assert run.stdout == control.stdout


@requires_gcc
def test_decode_of_transformed_output_stays_exact(tmp_path):
    """Every substituted region must still decode exactly: boundaries are
    the whole correctness argument, so the output re-verifies."""
    binary = _compile(tmp_path)
    elf = ELFParser(binary.read_bytes())
    _idx, text_sec = elf.get_text_section()
    td = elf.section_data(text_sec)
    new_td, rep = rewrite_text_section(
        td, 11, anchors=elf.get_text_anchors(text_sec),
        text_addr=text_sec["addr"], load_range=elf.load_vaddr_range())
    assert len(new_td) == len(td)

    pos = 0
    while pos < len(td):
        meta = _decode_x86_instruction(td, pos)
        if meta is None:
            break
        pos += meta["length"]
    # The transform of a fully-decodable .text never introduces an
    # undecodable instruction inside the original decode span.
    pos2 = 0
    while pos2 < pos:
        meta2 = _decode_x86_instruction(new_td, pos2)
        assert meta2 is not None, f"decode broke at {pos2:#x}"
        pos2 += meta2["length"]
