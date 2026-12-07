"""LA-765/766 regression pins: VM certificate authentication honesty."""
import copy
import os
import sys

sys.path.insert(0, ".")
from scripts.proofs.vm_correctness import VmProof, verify_certificate_dict


def test_la765_model_tamper_detected():
    os.environ.pop("NIXON_PROOF_HMAC_KEY", None)
    p = VmProof(pass_name="t", opcode="add", equivalent=True, solver_time_ms=5.0)
    cert = p.to_certificate_dict()
    bad = copy.deepcopy(cert)
    bad["equivalence_proof"]["model"] = {"injected": True}
    assert not verify_certificate_dict(bad)


def test_la765_content_binding_covers_model():
    src = open("scripts/proofs/vm_correctness.py").read()
    region = src.split("canonical = ")[1].split("sort_keys")[0]
    assert '"model"' in region and '"counterexample"' in region


def test_la766_unkeyed_honestly_labeled():
    os.environ.pop("NIXON_PROOF_HMAC_KEY", None)
    p = VmProof(pass_name="t", opcode="add", equivalent=True, solver_time_ms=5.0)
    assert p.authentication_level == "unkeyed_checksum_not_tamper_evidence"
    cert = p.to_certificate_dict()
    assert cert["authentication_is_not_proof_reverification"] is True


def test_la766_keyed_mode_labeled():
    os.environ["NIXON_PROOF_HMAC_KEY"] = "testkey"
    try:
        p = VmProof(pass_name="t", opcode="add", equivalent=True, solver_time_ms=5.0)
        assert p.authentication_level == "hmac_keyed_environment_dependent"
        assert verify_certificate_dict(p.to_certificate_dict())
    finally:
        os.environ.pop("NIXON_PROOF_HMAC_KEY", None)


def test_la765_walltime_not_authenticated_content():
    os.environ.pop("NIXON_PROOF_HMAC_KEY", None)
    p = VmProof(pass_name="t", opcode="add", equivalent=True, solver_time_ms=5.0)
    cert = p.to_certificate_dict()
    cert["equivalence_proof"]["solver_time_ms"] = 999.0
    # wall time is not authentication content -- editing it must not
    # invalidate the tag (it was never proof evidence)
    assert verify_certificate_dict(cert)


def test_la766_roundtrip_unkeyed():
    os.environ.pop("NIXON_PROOF_HMAC_KEY", None)
    p = VmProof(pass_name="t", opcode="add", equivalent=True, solver_time_ms=5.0)
    assert verify_certificate_dict(p.to_certificate_dict())
