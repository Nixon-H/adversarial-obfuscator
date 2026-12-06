"""LA-767/768: watermark proof honesty and secret hygiene.

LA-768: proof objects retained the watermark plaintext -- the
ownership secret -- in fields and hash preimages.  LA-767: the proof
evaluates toy state transformations, never the real embedding.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_plaintext_never_retained():
    from scripts.proofs.watermark_survivability import WatermarkSurvivabilityProver, Transformation
    p = WatermarkSurvivabilityProver(timeout_ms=5000)
    secret = "ownership-secret-wm-xkcd"
    proof = p.prove_survives_pass(secret, Transformation(name="id", fn=lambda s: dict(s)))
    assert secret not in proof.watermark, \
        "proof objects must never retain the ownership secret -- that was LA-768"
    assert secret not in str(proof.to_certificate_dict())


def test_digest_form_consistent():
    import hashlib
    from scripts.proofs.watermark_survivability import WatermarkSurvivabilityProver, Transformation
    p = WatermarkSurvivabilityProver(timeout_ms=5000)
    proof = p.prove_survives_pass("wm", Transformation(name="id", fn=lambda s: dict(s)))
    assert proof.watermark == hashlib.sha256(b"wm").hexdigest()


def test_evaluation_basis_labeled():
    from scripts.proofs.watermark_survivability import WatermarkSurvivabilityProver, Transformation
    p = WatermarkSurvivabilityProver(timeout_ms=5000)
    proof = p.prove_survives_pass("wm", Transformation(name="id", fn=lambda s: dict(s)))
    d = proof.to_certificate_dict()
    assert d["evaluation_basis"] == "abstract_state_model_not_real_embedding", \
        "toy transformations must never read as real-artifact validation -- LA-767"
    assert d["real_artifact_validated"] is False


def test_positive_control_survives_identity():
    from scripts.proofs.watermark_survivability import WatermarkSurvivabilityProver, Transformation
    p = WatermarkSurvivabilityProver(timeout_ms=5000)
    proof = p.prove_survives_pass("wm", Transformation(name="id", fn=lambda s: dict(s)))
    assert proof.survived is True, "identity transformation must still survive"
