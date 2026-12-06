"""
verifier/independent_chain.py

Purpose:
Verifier-local certificate-chain parsing and hash-chain validation.

Security Relevance:
LA-1023: the verifier previously imported the certificate implementation
from scripts.certificates -- the same producer-side repository module whose
output it exists to check.  A compromised pipeline could then compromise
the verifier's chain-validation logic (e.g. a validate_chain that always
returns True), voiding the independence the verifier's docstring promises.
This module is the verifier's OWN implementation: it shares the on-disk
JSON format (a protocol constant both sides must agree on) but no code
with the producer.

Residual trust scope, honestly stated: the verifier still ships inside the
same source tree, so true deployment independence requires distributing
the verifier separately from the obfuscator.  What this module guarantees
is implementation independence -- no import of producer proof or
certificate logic anywhere in the verification path.

Dependencies:
- stdlib only (json parsing performed by the caller)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class VerifierCertificate:
    """Verifier-local parse of one certificate record.

    Field types are intentionally permissive at parse time (the producer
    format is a protocol constant); semantic validation -- hash linkage,
    validation verdicts, proof re-execution -- is the verifier's job in
    standalone_verifier, and wrongly-typed content fails closed there
    through the hash-binding and verdict checks.
    """
    pass_name: str
    input_hash: str
    output_hash: str
    equivalence_proof: object
    duration_ms: object
    timestamp: object
    validated: object


@dataclass
class VerifierChain:
    certificates: List[VerifierCertificate] = field(default_factory=list)
    chain_validated: bool = False


def parse_certificate(obj: dict) -> VerifierCertificate:
    """Parse one certificate record, strict on presence.

    Raises KeyError on missing fields and TypeError on non-mapping input,
    matching the failure contract the standalone verifier already handles
    as a clean deserialization failure.
    """
    if not isinstance(obj, dict):
        raise TypeError("certificate record is not a JSON object")
    return VerifierCertificate(
        pass_name=obj["pass_name"],
        input_hash=obj["input_hash"],
        output_hash=obj["output_hash"],
        equivalence_proof=obj["equivalence_proof"],
        duration_ms=obj["duration_ms"],
        timestamp=obj["timestamp"],
        validated=obj["validated"],
    )


def parse_chain(chain_data) -> VerifierChain:
    """Parse a certificate-chain JSON document (dict form).

    Raises KeyError/TypeError on malformed input -- the caller treats these
    as clean deserialization failures.
    """
    if not isinstance(chain_data, dict):
        raise TypeError("certificate chain document is not a JSON object")
    certs_raw = chain_data["certificates"]
    if not isinstance(certs_raw, list):
        raise TypeError("certificates field is not a list")
    return VerifierChain(
        certificates=[parse_certificate(c) for c in certs_raw],
        chain_validated=bool(chain_data.get("chain_validated", False)),
    )


def validate_hash_chain(chain: VerifierChain) -> bool:
    """Verifier-local hash-linkage validation.

    Checks that each certificate's output_hash equals the next
    certificate's input_hash -- the tamper-evidence linkage.  This is a
    reimplementation, not an import, of the producer-side logic: a
    compromised producer module cannot weaken this check.  Verdict gating
    (validated flags, proof re-execution) is NOT part of hash linkage and
    is enforced separately by the standalone verifier.
    """
    certs = chain.certificates
    for i in range(1, len(certs)):
        prev = certs[i - 1]
        curr = certs[i]
        if not isinstance(prev.output_hash, str) or not isinstance(curr.input_hash, str):
            chain.chain_validated = False
            return False
        if prev.output_hash != curr.input_hash:
            chain.chain_validated = False
            return False
    chain.chain_validated = True
    return True
