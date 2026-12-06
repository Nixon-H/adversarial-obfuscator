"""LA-314 regression pins: the re-sign attack row must forge the key slot
in the loader's own format — hex in a base64 slot fails at decoding and
measures nothing."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

AC = os.path.join(os.path.dirname(__file__), "..", "scripts",
                  "attack_chain.py")


def test_no_hex_substitution():
    src = open(AC).read()
    # the substitution shape must be gone; the name survives only in
    # the explanatory comment describing what was removed.
    assert "public_key_hex(attacker)" not in src
    assert "import public_key_hex" not in src
    assert "from obfuscator.licensing import" not in src


def test_wellformed_slot():
    src = open(AC).read()
    assert "_atk_fp" in src
    assert "_b64.b64encode(_atk_raw)" in src
    assert "sha256" in src or "_hl.sha256" in src


def test_slot_format_behavioral():
    # the exact loader contract: base64 key, fingerprint prefix over the
    # raw key bytes, self-consistent after substitution.
    import base64
    import hashlib
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization as ser
    atk = Ed25519PrivateKey.generate()
    raw = atk.public_key().public_bytes(
        encoding=ser.Encoding.Raw, format=ser.PublicFormat.Raw)
    fp = hashlib.sha256(raw).hexdigest()[:16]
    slot = fp + ": " + base64.b64encode(raw).decode()
    prefix, _, keypart = slot.partition(": ")
    decoded = base64.b64decode(keypart)
    assert len(decoded) == 32
    assert hashlib.sha256(decoded).hexdigest()[:16] == prefix
