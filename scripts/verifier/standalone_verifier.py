"""
verifier/standalone_verifier.py

Purpose:
The main verification engine. Extracts a proof section from a binary,
deserializes the certificate chain, validates hash-chain integrity, and
optionally re-runs SMT validation on each proof.

Security Relevance:
This is the trust anchor for the entire proof-carrying obfuscation system.
The verifier must be simple, auditable, and dependency-minimal to minimize
the chance of bugs that would accept invalid proofs.

Dependencies:
- scripts.certificates.certificate (Certificate, CertificateChain)
- scripts.verifier.binary_reader   (BinaryReader)
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import List

from scripts.certificates.certificate import Certificate, CertificateChain
from scripts.verifier.binary_reader import BinaryReader


@dataclass
class VerificationResult:
    passed: bool
    certificates: List[Certificate]
    chain_valid: bool
    errors: List[str]
    authentication: str = "self-consistency-only"

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "num_certificates": len(self.certificates),
            "chain_valid": self.chain_valid,
            "errors": self.errors,
            "authentication": self.authentication,
        }


class StandaloneVerifier:
    def __init__(self, re_verify_proofs: bool = False):
        self.reader = BinaryReader()
        self.re_verify_proofs = re_verify_proofs

    @staticmethod
    def _pre_embedding_binary_bytes(binary_path: str) -> bytes:
        with open(binary_path, "rb") as f:
            data = f.read()
        # LA-760: ELF binaries use authenticode-style exclusion hashing --
        # the digest covers the final binary excluding the proof section
        # content (post-embedding reconstruction is impossible after
        # section-table relocation, so the binding semantics changed with
        # the embedding).
        if data[:4] == b"\x7fELF":
            try:
                proof_off, proof_size = BinaryReader._locate_elf_proof(data)
                return data[:proof_off] + data[proof_off + proof_size:]
            except ValueError:
                return data
        # Text artifacts: both production embedders append exactly
        # "\n# <START>:...".  The pre-image is everything before that
        # introducer, not merely everything before START (which would
        # retain the "\n# " bytes).
        for marker in (BinaryReader.PROOF_START, BinaryReader.TRAILER_START):
            introducer = b"\n# " + marker
            start = data.find(introducer)
            if start >= 0:
                return data[:start]
        return data

    def verify(self, binary_path: str) -> VerificationResult:
        errors = []
        try:
            proof_data = self.reader.extract_proof_section(binary_path)
        except ValueError as e:
            return VerificationResult(
                passed=False, certificates=[],
                chain_valid=False, errors=[str(e)],
            )
        try:
            chain_data = json.loads(proof_data.decode("utf-8"))
            if isinstance(chain_data, dict):
                chain = CertificateChain.from_json(json.dumps(chain_data))
            else:
                chain = CertificateChain.from_json(proof_data.decode("utf-8"))
        # LA-1022: ValueError is the honest deserialization-failure surface:
        # it covers UnicodeDecodeError (non-UTF8 proof bytes), JSONDecodeError
        # (malformed JSON), and any ValueError raised inside the certificate
        # parser -- all of which are malformed-proof inputs the verifier must
        # reject cleanly rather than crashing on.  KeyError/TypeError cover
        # missing and wrongly-typed certificate fields.
        except (ValueError, KeyError, TypeError) as e:
            return VerificationResult(
                passed=False, certificates=[],
                chain_valid=False, errors=[f"Proof deserialization failed: {e}"],
            )
        if not chain.certificates:
            return VerificationResult(
                passed=False, certificates=[],
                chain_valid=False, errors=["Empty certificate chain"],
            )

        expected_binary_hash = None
        if isinstance(chain_data, dict):
            value = chain_data.get("binary_hash")
            if isinstance(value, str):
                expected_binary_hash = value
        elif isinstance(chain_data, list):
            values = [
                c.get("binary_hash")
                for c in chain_data
                if isinstance(c, dict) and isinstance(c.get("binary_hash"), str)
            ]
            if values and len(values) == len(chain_data) and len(set(values)) == 1:
                expected_binary_hash = values[0]
        # LA-1289: the pre-image binding covers only bytes BEFORE the proof
        # section.  Content after the proof-end marker is post-embedding
        # injection by definition (production embedders append the proof
        # last, ending with a single newline) -- in a text artifact it is
        # executable, and it must fail verification.
        try:
            with open(binary_path, "rb") as _f:
                _raw = _f.read()
            if _raw[:4] != b"\x7fELF":
                _endpos = -1
                for _em in (self.reader.TRAILER_END, self.reader.PROOF_END):
                    _p = _raw.find(_em)
                    if _p >= 0:
                        _endpos = max(_endpos, _p + len(_em))
                if _endpos >= 0:
                    _trailing = _raw[_endpos:]
                    if _trailing.strip(b"\r\n"):
                        errors.append(
                            "content present after proof section end -- "
                            "post-embedding modification")
        except OSError:
            pass
        if expected_binary_hash is None:
            errors.append("Proof section lacks a binary hash binding")
        else:
            actual_binary_hash = hashlib.sha256(
                self._pre_embedding_binary_bytes(binary_path)
            ).hexdigest()
            if not hmac.compare_digest(actual_binary_hash, expected_binary_hash):
                errors.append("Binary hash does not match proof-section binding")

        # LA-1018/1019: cryptographic trust anchor.  The embedded
        # self-attested hashes prove nothing against adversarial
        # modification; the Ed25519 signature verified against the
        # VERIFIER's own configured public keys is what forgery cannot
        # survive.  Unsigned chains degrade honestly to
        # self-consistency-only evidence.
        authentication = "self-consistency-only: unsigned proof chain -- " \
            "tamper-evidence limited to accidental corruption"
        sig = chain_data.get("proof_signature") if isinstance(chain_data, dict) else None
        if isinstance(sig, dict):
            try:
                from scripts.artifact_sign import (
                    verify_proof_payload, resolve_ed25519_public_keys)
                pubkeys = resolve_ed25519_public_keys()
                key_id = sig.get("key_id", "")
                pub_hex = pubkeys.get(key_id) if isinstance(pubkeys, dict) else None
                if pub_hex:
                    payload = dict(chain_data)
                    payload.pop("proof_signature", None)
                    if verify_proof_payload(payload, bytes.fromhex(pub_hex), sig):
                        authentication = "ed25519-authenticated (key %s)" % key_id
                    else:
                        errors.append("Proof-chain signature verification FAILED "
                                      "-- forged or corrupted chain")
                else:
                    authentication = ("unverifiable: no configured public key "
                                      "for key_id %s" % key_id)
                    errors.append("Proof-chain signed with unknown key -- "
                                  "cannot authenticate")
            except Exception as exc:
                errors.append("Proof-signature verification error: %s"
                              % type(exc).__name__)

        chain_valid = chain.validate_chain()
        if not chain_valid:
            errors.append("Hash chain integrity check failed")

        # A certificate that itself records a negative validation verdict is
        # not valid evidence, even when its hashes happen to link.  Hash-only
        # chain checking is useful for tamper evidence, but it must not turn an
        # explicitly failed proof into a verification pass.
        for cert in chain.certificates:
            if cert.validated is not True:
                errors.append(
                    f"Certificate for {cert.pass_name} records validated=False"
                )

        if self.re_verify_proofs:
            # Re-verification must be bound to the expressions recorded by the
            # prover.  Replaying the certificate's free-form `formulas` is
            # unsound: `(assert false)` is trivially UNSAT and therefore made
            # every forged certificate pass.  Likewise, a stored
            # solver_result string is only an attestation, not a re-run.
            try:
                from scripts.proofs.proof_carrying import (
                    ProofCarryingObfuscator,
                    ProofCertificate,
                )
                proof_checker = ProofCarryingObfuscator(timeout_ms=30000)
            except Exception as e:
                errors.append(f"SMT re-verification unavailable: {e}")
                proof_checker = None
                ProofCertificate = None

            if proof_checker is not None:
                for cert in chain.certificates:
                    proof = cert.equivalence_proof
                    if not isinstance(proof, dict) or not proof:
                        errors.append(
                            f"Certificate for {cert.pass_name} has no proof data"
                        )
                        continue
                    payload = proof.get("proof") if isinstance(proof.get("proof"), dict) else proof
                    required = ("original_expr", "transformed_expr", "input_names", "input_size")
                    if not isinstance(payload, dict) or not all(payload.get(key) for key in required):
                        errors.append(
                            f"Certificate for {cert.pass_name} lacks expression-bound proof data"
                        )
                        continue
                    proof_cert = ProofCertificate(
                        transformation_name=cert.pass_name,
                        equivalent=cert.validated,
                        solver_time_ms=cert.duration_ms,
                        proof_json=payload,
                    )
                    try:
                        verified = proof_checker.verify_certificate(proof_cert)
                    except Exception as e:
                        errors.append(
                            f"Certificate for {cert.pass_name} SMT re-verification error: {e}"
                        )
                        continue
                    if not verified:
                        errors.append(
                            f"Certificate for {cert.pass_name} failed expression-bound SMT re-verification"
                        )
        passed = chain_valid and len(errors) == 0
        return VerificationResult(
            passed=passed,
            certificates=chain.certificates,
            chain_valid=chain_valid,
            errors=errors,
            authentication=authentication)

    def verify_chain(self, certificates: List[Certificate]) -> bool:
        chain = CertificateChain(certificates=certificates)
        return chain.validate_chain()
