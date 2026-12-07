"""LA-662/663 regression pins: complete ELF layout identity, bound nonce, atomic proof output."""
import ast
import os
import stat
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import scripts.ledger_proof as ledger_proof  # noqa: E402
from scripts.ledger_proof import (  # noqa: E402
    _atomic_write_bytes,
    compute_memory_layout_fingerprint,
    generate_ledger_proof,
    generate_proof_payload,
    parse_proof_payload,
    verify_ledger_proof,
)
from tests.test_ledger_proof import _make_elf64_with_text  # noqa: E402


def _segment(**overrides):
    segment = {
        "type": 1,
        "flags": 5,
        "offset": 0x100,
        "vaddr": 0x400000,
        "paddr": 0x400000,
        "filesz": 0x180,
        "memsz": 0x200,
        "align": 0x1000,
    }
    segment.update(overrides)
    return segment


def test_layout_fingerprint_sensitive_to_every_segment_identity_field():
    """Negative control for LA-662: formerly omitted fields now change the fingerprint."""
    base = [_segment()]
    baseline = compute_memory_layout_fingerprint(base)
    for field, replacement in (
        ("offset", 0x101),
        ("filesz", 0x181),
        ("align", 0x2000),
        ("paddr", 0x400001),
        ("vaddr", 0x400001),
        ("memsz", 0x201),
        ("flags", 7),
        ("type", 2),
    ):
        changed = [_segment(**{field: replacement})]
        assert compute_memory_layout_fingerprint(changed) != baseline, field


def test_layout_fingerprint_includes_order_count_and_nonload_headers():
    load = _segment()
    nonload = _segment(type=4, flags=0, offset=0x300, filesz=0x20, memsz=0, align=8)
    forward = compute_memory_layout_fingerprint([load, nonload])
    assert forward != compute_memory_layout_fingerprint([load])
    assert forward != compute_memory_layout_fingerprint([nonload, load])
    mutated_nonload = dict(nonload, align=16)
    assert forward != compute_memory_layout_fingerprint([load, mutated_nonload])


def test_incomplete_legacy_segment_shape_fails_closed():
    with pytest.raises(ValueError, match="incomplete ELF program-header identity"):
        compute_memory_layout_fingerprint([
            {"type": 1, "vaddr": 0x400000, "memsz": 0x200, "flags": 5},
        ])


def test_nonce_and_timestamp_are_inside_version2_binding():
    proof = {
        "text_hash": b"\x01" * 32,
        "merkle_root": b"\x02" * 32,
        "memory_layout_hash": b"\x03" * 32,
        "timestamp": 1234567890,
        "nonce": b"\x04" * 16,
        "text_section": b"test",
    }
    seed = b"\x05" * 32
    original = parse_proof_payload(generate_proof_payload(proof, seed))

    nonce_changed = dict(proof, nonce=b"\x06" * 16)
    timestamp_changed = dict(proof, timestamp=proof["timestamp"] + 1)
    for changed in (nonce_changed, timestamp_changed):
        parsed = parse_proof_payload(generate_proof_payload(changed, seed))
        assert parsed["binding"] != original["binding"], \
            "generation metadata must not be unauthenticated serialized noise"


def test_generated_proof_verifies_and_nonce_tamper_fails_closed(tmp_path):
    elf_path = _make_elf64_with_text(b"\x48\x31\xc0\xc3")
    try:
        payload = generate_ledger_proof(elf_path, str(tmp_path), build_seed=b"\x07" * 32)
        positive = verify_ledger_proof(elf_path, str(tmp_path))
        assert positive["verified"], positive
        assert positive["components"]["binding"]
        assert positive["nonce_semantics"] == "payload-binding-only_no-offline-freshness-proof"

        tampered = bytearray(payload)
        tampered[112] ^= 1  # first nonce byte; hashes remain intact
        (tmp_path / "ledger_proof.bin").write_bytes(bytes(tampered))
        negative = verify_ledger_proof(elf_path, str(tmp_path))
        assert not negative["verified"]
        assert negative["components"]["text_hash"]
        assert negative["components"]["merkle_root"]
        assert negative["components"]["memory_layout_hash"]
        assert not negative["components"]["binding"], \
            "a nonce swap outside the binding was the LA-663 fabrication"
    finally:
        os.unlink(elf_path)


def test_atomic_write_failure_preserves_previous_complete_file(tmp_path, monkeypatch):
    target = tmp_path / "ledger_proof.bin"
    target.write_bytes(b"previous-complete-proof")

    def failing_replace(_src, _dst):
        raise OSError("simulated interruption before rename")

    monkeypatch.setattr(ledger_proof.os, "replace", failing_replace)
    with pytest.raises(OSError, match="simulated interruption"):
        _atomic_write_bytes(str(target), b"truncated-new-data", mode=0o644)

    assert target.read_bytes() == b"previous-complete-proof"
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != "ledger_proof.bin"]
    assert leftovers == [], leftovers


def test_atomic_write_positive_install_and_generated_file_modes(tmp_path):
    target = tmp_path / "proof.bin"
    _atomic_write_bytes(str(target), b"complete", mode=0o644)
    assert target.read_bytes() == b"complete"
    assert stat.S_IMODE(target.stat().st_mode) == 0o644

    elf_path = _make_elf64_with_text(b"\xc3")
    out = tmp_path / "generated"
    try:
        generate_ledger_proof(elf_path, str(out), build_seed=b"\x08" * 32)
        assert stat.S_IMODE((out / "ledger_proof.seed").stat().st_mode) == 0o600
        assert not [p.name for p in out.iterdir() if p.name.endswith(".tmp")]
    finally:
        os.unlink(elf_path)


def test_stage06_uses_custody_preserving_generator():
    """Adjacent LA-659 completion: no seedless hand-rolled payload path survives."""
    import scripts.stages.stage06_package as stage06

    tree = ast.parse(open(stage06.__file__, encoding="utf-8").read())
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Attribute):
            calls.append(node.func.attr)
        elif isinstance(node.func, ast.Name):
            calls.append(node.func.id)
    assert "generate_ledger_proof" in calls
    assert "generate_proof_payload" not in calls
