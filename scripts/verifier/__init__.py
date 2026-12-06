"""
verifier/__init__

Purpose:
Proof-Carrying Obfuscation (PCO) verifier. Extracts proof certificates from
obfuscated binaries and independently validates them. This is the tool that
enables trustless verification: the verifier does not need to trust the
obfuscator, only the proof.

Security Relevance:
The verifier is the final line of defense. If the verifier accepts a bad
proof, the system's integrity is compromised. The verifier MUST be kept
simple, auditable, and independent of the obfuscation pipeline.

LA-1023 independence: certificate parsing, hash-chain validation, and SMT
re-verification are implemented verifier-locally (independent_chain,
independent_smt) directly on stdlib+z3 -- the verifier imports NO producer
proof or certificate logic, so a compromised pipeline cannot weaken the
checks.  Honest residual scope: both ship in one source tree; full
deployment independence requires distributing this package separately,
which its dependency-minimality (stdlib + z3 + a thin shared Ed25519
canonicalization protocol in artifact_sign) is designed to permit.

Dependencies:
- scripts.verifier.standalone_verifier (main verification logic)
- scripts.verifier.binary_reader       (proof section extraction)
- scripts.verifier.independent_chain   (verifier-local chain validation)
- scripts.verifier.independent_smt     (verifier-local SMT re-verification)
"""
from .standalone_verifier import StandaloneVerifier, VerificationResult
from .binary_reader import BinaryReader

__all__ = ["StandaloneVerifier", "VerificationResult", "BinaryReader"]
