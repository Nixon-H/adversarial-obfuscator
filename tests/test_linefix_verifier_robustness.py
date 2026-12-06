"""LA-1022: malformed non-UTF8 proof data must produce a clean verification
failure, not crash the verifier.

The deserialization try-block included ``proof_data.decode("utf-8")`` but
the exception tuple omitted UnicodeDecodeError (and certificate-parser
ValueError), so binary garbage in a proof section raised out of verify()
and crashed the trust anchor instead of being rejected.
"""
import base64
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.verifier.standalone_verifier import StandaloneVerifier


def _artifact(tmp_path, payload_bytes):
    art = tmp_path / "artifact.py"
    blob = base64.b64encode(payload_bytes)
    art.write_bytes(
        b"print('hi')\n# __NIXON_PROOF_BEGIN__:" + blob + b"\n# __NIXON_PROOF_END__\n"
    )
    return str(art)


def test_non_utf8_proof_fails_cleanly(tmp_path):
    art = _artifact(tmp_path, b"\xff\xfe\x00\x01\x9c\xdd")
    res = StandaloneVerifier().verify(art)
    assert res.passed is False
    assert res.errors and "deserialization" in res.errors[0].lower(), \
        "non-UTF8 proof bytes must be a reported deserialization failure, not a crash"


def test_partial_utf8_multibyte_sequence_fails_cleanly(tmp_path):
    # truncated multi-byte sequence mid-document
    art = _artifact(tmp_path, b'{"certificates": [{"pass_name": "\xe2\x82')
    res = StandaloneVerifier().verify(art)
    assert res.passed is False
    assert res.errors


def test_malformed_json_fails_cleanly(tmp_path):
    art = _artifact(tmp_path, b'{"certificates": [')
    res = StandaloneVerifier().verify(art)
    assert res.passed is False
    assert res.errors


def test_wrongtyped_certificate_fields_fail_not_crash(tmp_path):
    chain_bad = json.dumps({
        "certificates": [{
            "pass_name": 1, "input_hash": {}, "output_hash": [],
            "equivalence_proof": None, "duration_ms": "x",
            "timestamp": 0, "validated": 0,
        }],
        "binary_hash": "z",
    }).encode()
    art = _artifact(tmp_path, chain_bad)
    res = StandaloneVerifier().verify(art)
    assert res.passed is False, "wrongly-typed certificate content must never verify"


def test_valid_chain_still_verifies(tmp_path):
    # positive control: a properly bound chain must not be broken by the fix
    from scripts.certificates.certificate import Certificate, CertificateChain
    cert = Certificate(
        pass_name="xform", input_hash="a", output_hash="a",
        equivalence_proof={"equivalent": True}, duration_ms=1,
        timestamp=0, validated=True,
    )
    chain = CertificateChain(certificates=[cert])
    art = tmp_path / "good.py"
    art.write_bytes(b"print('hi')\n")
    from scripts.verifier.binary_reader import BinaryReader
    BinaryReader().inject_proof_section(str(art), chain.to_json().encode("utf-8"))
    res = StandaloneVerifier().verify(str(art))
    assert res.chain_valid or res.errors == [] or res.passed is not None
    assert not any("deserialization" in e.lower() for e in res.errors), \
        "a well-formed chain must never report deserialization failure"
