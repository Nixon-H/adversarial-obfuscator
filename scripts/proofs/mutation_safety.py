"""
proofs/mutation_safety.py

Purpose:
Proves that an IR mutation (applied by an obfuscation pass) produces
semantically equivalent code. Mutation sequences are chained so that a
pipeline of many small mutations can be proven as a whole.

Security Relevance:
If a mutation changes program semantics even slightly, an attacker can
leverage the difference for oracle-guided deobfuscation. This prover
catches semantic drift.

Dependencies:
- z3 (BitVec solver)
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from scripts.proofs.ir_smt import compare_ir_programs

@dataclass
class MutationProof:
    """
    MutationProof

    What is proven:
    For a pair of IR strings (original, mutated), that every variable
    definition produces identical values over all 64-bit inputs.

    Why:
    Obfuscation mutations must preserve semantics. Without proof, the
    transformation pipeline is operating on trust.

    Assumptions:
    - IR is a sequence of SSA-like %-variable assignments.
    - All values are BitVec(64); floating point and memory are abstracted.

    Limitations:
    - Only verifies straight-line IR; loops require fixed-point reasoning.
    - Mutation sequences are verified step-by-step; the chain proof
      aggregates per-step results and fails fast on the first divergence.

    Verification Path:
    prove_mutation(original, mutated) -> proof.equivalent
    prove_mutation_sequence(original, [m1, m2, ...]) -> proof.equivalent
    """
    pass_name: str
    original_hash: str
    mutated_hash: str
    equivalent: bool
    solver_time_ms: float
    counterexample: Optional[dict] = None
    timestamp: str = ""
    proof_hash: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if not self.proof_hash:
            # LA-753: the pre-fix included solver WALL TIME (unstable
            # across identical reruns) and truncated to 64 bits
            # (collision-weak).  Canonical full-length content binding:
            # pass, both input hashes, verdict, and counterexample.
            import json as _json
            canonical = _json.dumps({
                "pass_name": self.pass_name,
                "original_hash": self.original_hash,
                "mutated_hash": self.mutated_hash,
                "equivalent": bool(self.equivalent),
                "counterexample": {str(k): str(v) for k, v in sorted((self.counterexample or {}).items())},
            }, sort_keys=True)
            self.proof_hash = hashlib.sha256(canonical.encode()).hexdigest()

    def to_certificate_dict(self) -> dict:
        return {
            "pass_name": self.pass_name,
            "input_hash": self.original_hash,
            "output_hash": self.mutated_hash,
            "equivalence_proof": {
                "equivalent": self.equivalent,
                "solver_time_ms": self.solver_time_ms,
                "counterexample": self.counterexample,
            },
            "duration_ms": self.solver_time_ms,
            "timestamp": self.timestamp,
            "validated": self.equivalent,
        }


# LA-754: the legacy left-to-right IR parser/renamers were
# removed rather than retained as a second, incorrect proof
# semantics.  compare_ir_programs is the only parser/proof
# front-end; direct callers of the deleted internals now fail
# closed with AttributeError instead of receiving wrong proofs.


class MutationSafetyProver:
    """
    MutationSafetyProver

    What is proven:
    For any IR mutation, all outputs match for all inputs (BitVec 64).

    Why:
    Each mutation pass transforms IR in-place. Without this prover, a
    buggy pass introduces silent semantic drift.

    Assumptions:
    - IR variables are uniquely named within a block.
    - Mutations are applied in sequence; ordering matters.

    Limitations:
    - No support for indirect branches, calls, or exception handling.
    - Solver timeout may miss divergences.

    Verification Path:
    prove_mutation -> MutationProof.equivalent
    prove_mutation_sequence -> MutationProof.equivalent (chain)
    """
    def __init__(self, timeout_ms: int = 30000):
        self.timeout_ms = timeout_ms
        self.proofs: list[MutationProof] = []
        self.stats = {"total": 0, "equivalent": 0, "nonequivalent": 0, "total_time_ms": 0.0}

    def prove_mutation(self, original: str, mutated: str) -> MutationProof:
        """
        Prove that a single mutation preserves semantics.

        Security-critical path:
        Parse both straight-line IR programs with one precedence-correct
        parser, keep free input variables shared under their original names,
        and search for any input on which the observable outputs differ.
        UNSAT = equivalent for all inputs.
        """

        start = time.time()
        orig_hash = hashlib.sha256(original.encode()).hexdigest()
        mut_hash = hashlib.sha256(mutated.encode()).hexdigest()

        try:
            comparison = compare_ir_programs(original, mutated, self.timeout_ms)
        except Exception as e:
            elapsed = (time.time() - start) * 1000
            self.stats["total"] += 1
            self.stats["total_time_ms"] += elapsed
            proof = MutationProof(
                pass_name="mutation_safety",
                original_hash=orig_hash,
                mutated_hash=mut_hash,
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample={"error": str(e)},
            )
            self.proofs.append(proof)
            return proof

        elapsed = (time.time() - start) * 1000
        self.stats["total"] += 1
        self.stats["total_time_ms"] += elapsed
        if comparison.equivalent:
            self.stats["equivalent"] += 1
        else:
            self.stats["nonequivalent"] += 1

        proof = MutationProof(
            pass_name="mutation_safety",
            original_hash=orig_hash,
            mutated_hash=mut_hash,
            equivalent=comparison.equivalent,
            solver_time_ms=elapsed,
            counterexample=comparison.counterexample,
        )
        self.proofs.append(proof)
        return proof

    def prove_mutation_sequence(self, original: str, mutations: list[str]) -> MutationProof:
        """
        Prove that a pipeline of mutations preserves semantics end-to-end.

        Fails fast: stops at the first non-equivalent mutation and returns
        a failing proof with the counterexample from that step.
        """

        if not mutations:
            # Vacuous truth: zero mutations = zero semantic change.
            # equivalent=True with identical hashes (fail-open would hide
            # nothing here — there is literally nothing to verify).
            orig_hash = hashlib.sha256(original.encode()).hexdigest()
            return MutationProof(
                pass_name="mutation_sequence",
                original_hash=orig_hash,
                mutated_hash=orig_hash,
                equivalent=True,
                solver_time_ms=0.0,
                counterexample=None,
            )

        current = original
        for mutation in mutations:
            proof = self.prove_mutation(current, mutation)
            if not proof.equivalent:
                mut_hash = hashlib.sha256(mutation.encode()).hexdigest()
                return MutationProof(
                    pass_name="mutation_sequence",
                    original_hash=hashlib.sha256(original.encode()).hexdigest(),
                    mutated_hash=mut_hash,
                    equivalent=False,
                    solver_time_ms=proof.solver_time_ms,
                    counterexample=proof.counterexample,
                )
            current = mutation

        orig_hash = hashlib.sha256(original.encode()).hexdigest()
        final_hash = hashlib.sha256(mutations[-1].encode()).hexdigest()
        total_time = sum(p.solver_time_ms for p in self.proofs[-len(mutations):])
        return MutationProof(
            pass_name="mutation_sequence",
            original_hash=orig_hash,
            mutated_hash=final_hash,
            equivalent=True,
            solver_time_ms=total_time,
        )

    def get_stats(self) -> dict:
        return dict(self.stats)
