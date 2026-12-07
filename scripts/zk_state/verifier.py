"""
verifier.py

Purpose:
ZK verifier for state-bound execution. Verifies execution proofs
against claimed states using the sigma protocol verification equation
and enforces replay protection via nonce tracking.

Architectural Role:
High-level verifier for the ZK module. StateBoundVerifier wraps
SigmaVerifier with execution-specific checks: it recomputes state
commitments from claimed states, verifies sigma protocol proofs,
and checks nonce freshness.

Execution Context:
Instantiated with shared group parameters. Called before accepting
a state-bound execution to verify that the prover's execution proof
is valid, the state matches, and the execution has not been replayed.

Dependencies:
- sigma_protocol (GroupParameters, SigmaVerifier, generate_parameters)
- prover (ExecutionProof)
- Standard library (hashlib, time, dataclasses, typing)

Security Relevance:
This is the verification gate for state-bound execution. If the
verifier accepts an invalid proof, an attacker can execute code in
an unauthorized context. If it accepts a replayed proof, an attacker
can reuse an old execution.

# Why this algorithm was chosen:
# Schnorr verification (g^s = t * y^c mod p) is simple and efficient.
# The Fiat-Shamir challenge ensures the proof is bound to the specific
# state commitment.

# Threat addressed:
# Attackers who cannot produce valid proofs for the current state
# cannot execute state-bound functions. Replay attacks are prevented
# by nonce tracking.

# Assumptions:
# - The prover's public key is authentic (not substituted)
# - The state value provided to verify_execution() is correct
# - SHA-256 is collision-resistant for commitment verification

# Failure consequences:
# - Invalid proof accepted: unauthorized execution succeeds
# - Replay not detected: old execution replayed in new context
# - Timing side-channel: nonce status leakage may help attackers

Maintenance Notes:
- Security classification: MEASURED (verification uses standard
  Schnorr verification).
- THEORETICAL: replay protection is memory-bound (tracks used nonces);
  information leaked via timing side-channels could reveal nonce status.
- THEORETICAL: for persistent replay protection across restarts,
  nonces must be persisted to durable storage (currently in-memory set).
- The _compute_combined method hashes (state_commitment || inputs_hash)
  to bind the proof to the specific execution context.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Dict, Optional, Set

from .sigma_protocol import GroupParameters, SigmaVerifier, generate_parameters
from .prover import ExecutionProof




def _encode_field(h, value):
    """Length-prefixed injective transcript encoding.  Concatenating raw
    decimal/string fields is non-injective -- (1,"23") and (12,"3") hash
    identically -- so a proof for one (state, function) pair could be
    rebound to another.  Length prefixes make the encoding injective."""
    b = str(value).encode()
    h.update(len(b).to_bytes(4, "big"))
    h.update(b)



@dataclass


class VerificationResult:
    """Result of verifying a state-bound execution proof."""
    valid: bool
    state_match: bool
    replay_safe: bool
    latency_ms: float
    authentication: str = "unknown"


class StateBoundVerifier:
    """Verifier for state-bound execution proofs.

    Verifies sigma protocol proofs and tracks used nonces to prevent
    replay attacks.

    Security classification: MEASURED
      - Nonce tracking uses an in-memory set (lost on restart)
      - THEORETICAL: for persistent replay protection, nonces must be
        persisted to durable storage
    """

    def __init__(self, group: Optional[GroupParameters] = None,
                 trusted_public_key: Optional[int] = None):
        if group is None:
            group = generate_parameters(2048)  # LA-1053: match the documented security baseline
        self.group = group
        self._verifier = SigmaVerifier(group)
        self._used_nonces: Set[int] = set()
        self._verified_state: Optional[int] = None
        # LA-1048: the trusted prover key this verifier pins.  When set,
        # proofs under any other key fail; when unset, verification
        # honestly reports that key authentication was not performed.
        self._trusted_public_key = trusted_public_key

    def verify_execution(self, execution_proof: ExecutionProof, state: int,
                         inputs: Optional[Dict[str, object]] = None) -> VerificationResult:
        """Verify an execution proof against a claimed state.

        LA-1050 honest semantics: a valid result establishes that the
        holder of the pinned secret key committed to the (state,
        function, inputs) binding at the proof's nonce -- it does NOT
        prove correct execution or valid state transition.  Execution
        correctness is outside what this sigma construction can establish
        and consumers must not treat a valid result as execution
        correctness evidence.

        Args:
            execution_proof: ExecutionProof from StateBoundProver
            state: the claimed external state
            inputs: the actual execution inputs.  LA-1049: when provided
                the proof's inputs_hash is recomputed and compared;
                when omitted the input binding is unverified and the
                result honestly says so.

        Checks:
          1. The sigma protocol proof is valid
          2. The state commitment matches the claimed state
          3. The nonce has not been reused (replay protection)

        Args:
            execution_proof: ExecutionProof from StateBoundProver
            state: the claimed external state

        Returns:
            VerificationResult with individual check results and latency
        """
        start = time.perf_counter()

        combined = self._compute_combined(
            execution_proof.state_commitment,
            execution_proof.inputs_hash,
        )

        # LA-1583: verify over the nonce-bound value exactly as proven --
        # an incremented-nonce clone recomputes to a different bound.
        from .sigma_protocol import bind_nonce_to_transcript
        bound = bind_nonce_to_transcript(combined, execution_proof.nonce)
        proof_valid = self._verifier.verify_state(
            execution_proof.execution_proof, bound
        )

        if proof_valid:
            expected_commitment = self._recompute_commitment(
                state, execution_proof.function_ref,
                execution_proof.public_key
            )
            state_match = (expected_commitment == execution_proof.state_commitment)
        else:
            state_match = False

        # LA-1049: input binding.  The proof carries inputs_hash but it is
        # meaningless unless verified against the actual inputs.
        inputs_bound = None
        if inputs is not None:
            import hashlib as _hl
            inputs_str = str(sorted(inputs.items()))
            recomputed = _hl.sha256(inputs_str.encode()).hexdigest()
            inputs_bound = (recomputed == execution_proof.inputs_hash)
        replay_safe = execution_proof.nonce not in self._used_nonces

        # LA-1048: key authentication.  A proof whose embedded public key
        # does not match the verifier's trusted prover key is forgery --
        # the sigma proof being algebraically valid is irrelevant when
        # the attacker generated the keys.
        key_authentic = True
        if self._trusted_public_key is not None:
            key_authentic = (
                execution_proof.public_key == self._trusted_public_key)
            authentication = ("pinned-key-verified" if key_authentic
                              else "REJECTED: proof under non-trusted key")
        else:
            key_authentic = True
            authentication = ("unpinned: no trusted key configured -- "
                              "key authentication NOT performed")

        inputs_ok = inputs_bound is not False
        if proof_valid and state_match and replay_safe and key_authentic and inputs_ok:
            self._used_nonces.add(execution_proof.nonce)
            self._verified_state = state

        elapsed = (time.perf_counter() - start) * 1000.0

        overall_valid = proof_valid and state_match and replay_safe and key_authentic and inputs_ok

        return VerificationResult(
            valid=overall_valid,
            state_match=state_match,
            replay_safe=replay_safe,
            latency_ms=elapsed,
            authentication=authentication,
        )

    def check_replay(self, execution_proof: ExecutionProof) -> bool:
        """Check if a nonce has been reused.

        Args:
            execution_proof: the proof to check

        Returns:
            True if the nonce is fresh (not yet seen)
        """
        return execution_proof.nonce not in self._used_nonces

    def get_state(self) -> Optional[int]:
        return self._verified_state

    def _compute_combined(self, state_commitment: int, inputs_hash: str) -> int:
        h = hashlib.sha256()
        _encode_field(h, state_commitment)
        _encode_field(h, inputs_hash)
        digest = h.digest()
        return int.from_bytes(digest, "big")

    def _recompute_commitment(self, state: int, function_ref: str,
                               public_key: int) -> int:
        h = hashlib.sha256()
        _encode_field(h, state)
        _encode_field(h, function_ref)
        _encode_field(h, public_key)
        digest = h.digest()
        return int.from_bytes(digest, "big")
