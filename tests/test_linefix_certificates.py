"""LA-344/345 regression pins: certificate CLI must not fabricate proofs,
and verification must reject failed/unvalidated proofs and empty chains."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CERT = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "certificates", "certificate.py")
MAIN = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "certificates", "__main__.py")


def test_empty_chain_invalid():
    from scripts.certificates.certificate import CertificateChain
    c = CertificateChain(certificates=[])
    assert c.validate_chain() is False


def test_empty_chain_check_present():
    src = open(CERT).read()
    assert "if not self.certificates:" in src


def test_cli_verification_is_strict():
    src = open(MAIN).read()
    # no bare validate_chain() remains in the CLI
    assert "chain.validate_chain()" + chr(10) not in src.replace("chain.validate_chain(verify_proofs=True)", "")
    assert src.count("verify_proofs=True") >= 2


def test_generate_is_honestly_self_attested():
    src = open(MAIN).read()
    assert "validated=False" in src
    assert "self_attested" in src
    # the fabricated affirmative verdict shape is gone
    assert 'emit_certificate(pname, text, next_text, {"equivalent": True}, 1.0)' not in src


def test_unvalidated_chain_fails_verification():
    from scripts.certificates.certificate import (
        CertificateChain, emit_certificate)
    c1 = emit_certificate("mba", "a", "b", {"equivalent": None}, 0.0,
                          validated=False)
    chain = CertificateChain(certificates=[c1])
    assert chain.validate_chain(verify_proofs=True) is False
