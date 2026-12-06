"""LA-259 regression pins: seeded builds must derive the ephemeral-ISA
opcode map deterministically from the build seed."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_ephemeral_isa_seed_derived_when_seeded():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    block = src.split("generate_ephemeral_opcode_map", 1)[0][-600:]
    assert "ephemeral-isa:%s" in src
    assert "hashlib.sha256" in block or "ephemeral-isa" in block


def test_unseeded_builds_keep_entropy():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    # fresh entropy must remain the unseeded path (per-build variation is
    # the feature there)
    assert "secrets.token_bytes(32)" in src


def test_opcode_map_deterministic_per_seed():
    import hashlib
    from vm.ephemeral_isa import generate_ephemeral_opcode_map
    s1 = hashlib.sha256(b"ephemeral-isa:42").digest()
    s2 = hashlib.sha256(b"ephemeral-isa:42").digest()
    s3 = hashlib.sha256(b"ephemeral-isa:43").digest()
    assert generate_ephemeral_opcode_map(s1) == generate_ephemeral_opcode_map(s2)
    assert generate_ephemeral_opcode_map(s1) != generate_ephemeral_opcode_map(s3)
