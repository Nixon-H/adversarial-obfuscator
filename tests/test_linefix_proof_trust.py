"""LA-1018/1019: proof-chain trust anchor.

LA-1018: the 'trustless' verifier accepted self-attested forged chains --
every certificate hash and binding attacker-controlled, no trust anchor.
LA-1019: the binary hash binding was written into the same unsigned proof
section -- tamper-evident only against accidental corruption since an
adversary rewrites both binary and binding.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_sign_verify_roundtrip(monkeypatch):
    monkeypatch.setenv("NIXON_ARTIFACT_ED25519_KEY", "bb" * 32)
    from scripts.artifact_sign import (
        sign_proof_payload, verify_proof_payload,
        ed25519_public_hex, _ed25519_private_from_hex)
    payload = {"certificates": [{"pass_name": "x"}], "binary_hash": "aa"}
    sig = sign_proof_payload(payload)
    assert sig is not None, "signing must engage when a key is configured"
    pub = bytes.fromhex(ed25519_public_hex(_ed25519_private_from_hex("bb" * 32)))
    assert verify_proof_payload(payload, pub, sig)


def test_forged_chain_fails(monkeypatch):
    monkeypatch.setenv("NIXON_ARTIFACT_ED25519_KEY", "bb" * 32)
    from scripts.artifact_sign import (
        sign_proof_payload, verify_proof_payload,
        ed25519_public_hex, _ed25519_private_from_hex)
    payload = {"certificates": [], "binary_hash": "aa"}
    sig = sign_proof_payload(payload)
    forged = {"certificates": [], "binary_hash": "ff"}
    pub = bytes.fromhex(ed25519_public_hex(_ed25519_private_from_hex("bb" * 32)))
    assert not verify_proof_payload(forged, pub, sig), \
        "accepting forged chains was LA-1018"


def test_verifier_has_trust_anchor_logic():
    src = open(ROOT + "/scripts/verifier/standalone_verifier.py", encoding="utf-8").read()
    assert "resolve_ed25519_public_keys" in src, \
        "the verifier trust anchor is its OWN configured keys, not artifact content"
    assert "self-consistency-only" in src, \
        "unsigned chains must degrade to honest labeling"


def test_injection_signs_when_keyed():
    src = open(ROOT + "/scripts/proofs/proof_carrying.py", encoding="utf-8").read()
    assert "sign_proof_payload" in src
    src2 = open(ROOT + "/scripts/verifier/binary_reader.py", encoding="utf-8").read()
    assert "sign_proof_payload" in src2, "both injection paths must sign"
