"""LA-758: proof-carrying certificates bind artifacts cryptographically.

Certificates were self-authored and unauthenticated -- nothing bound
them to the artifacts they certify, so substituted artifact pairs
could carry valid proofs of something else.  Artifact digests now
bind into the certificate and verification fails closed on mismatch.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_genuine_artifacts_verify():
    import z3
    from scripts.proofs.proof_carrying import ProofCarryingObfuscator
    pct = ProofCarryingObfuscator(timeout_ms=5000)
    x = z3.BitVec("x", 64)
    cert = pct.prove_equivalence("t", x + 0, x, [x],
                                 original_artifact=b"aaa",
                                 transformed_artifact=b"bbb")
    assert cert.equivalent, "positive control: x+0 == x must still prove"
    assert pct.verify_certificate(cert, b"aaa", b"bbb")


def test_substituted_artifact_fails():
    import z3
    from scripts.proofs.proof_carrying import ProofCarryingObfuscator
    pct = ProofCarryingObfuscator(timeout_ms=5000)
    x = z3.BitVec("x", 64)
    cert = pct.prove_equivalence("t", x + 0, x, [x],
                                 original_artifact=b"aaa",
                                 transformed_artifact=b"bbb")
    assert not pct.verify_certificate(cert, b"WRONG", b"bbb"), \
        "substituted artifacts must never verify -- that was LA-758"
    assert not pct.verify_certificate(cert, b"aaa", b"WRONG")


def test_binding_digests_present():
    import z3
    from scripts.proofs.proof_carrying import ProofCarryingObfuscator
    import hashlib
    pct = ProofCarryingObfuscator(timeout_ms=5000)
    x = z3.BitVec("x", 64)
    cert = pct.prove_equivalence("t", x + 0, x, [x],
                                 original_artifact=b"aaa",
                                 transformed_artifact=b"bbb")
    assert cert.proof_json["original_artifact_sha256"] == hashlib.sha256(b"aaa").hexdigest()
    assert cert.proof_json["transformed_artifact_sha256"] == hashlib.sha256(b"bbb").hexdigest()


def test_unbound_cert_still_verifies_exprs():
    """Positive control: expr re-verification intact without artifacts."""
    import z3
    from scripts.proofs.proof_carrying import ProofCarryingObfuscator
    pct = ProofCarryingObfuscator(timeout_ms=5000)
    x = z3.BitVec("x", 64)
    cert = pct.prove_equivalence("t", x + 0, x, [x])
    assert pct.verify_certificate(cert), \
        "solver re-verification must remain intact for unbound certs"
