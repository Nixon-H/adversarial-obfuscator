"""
proofs/jit_reassembly.py

Purpose:
Proves that JIT-reassembled code fragments are semantically equivalent to the
original IR from which they were derived. Uses Z3 SMT to compare IR blocks
before and after reassembly.

Security Relevance:
JIT compilation is a common attack surface — if the reassembled code diverges
from the original IR, an attacker can supply crafted inputs that exploit the
divergence to break out of the obfuscation sandbox. This prover detects such
divergence.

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
class JITProof:
    """
    JITProof

    What is proven:
    For a given fragment IR and its JIT-compiled IR, that every variable
    definition produces identical values under all inputs.

    Why:
    The JIT compiler may reorder, inline, or specialize instructions. An
    incorrect reassembly silently produces wrong results.

    Assumptions:
    - Both IR snippets use the same 64-bit BitVec semantics.
    - All variables are SSA-like (each defined once).
    - Solver timeout may prevent full verification.

    Limitations:
    - Only verifies straight-line IR blocks; loops, calls, and memory are
      approximated.
    - Proof is at the IR level, not at the native code level — a correct IR
      translation does not guarantee correct code generation.

    Verification Path:
    1. Call prove_fragment(fragment_ir, jit_code).
    2. Assert proof.equivalent == True.
    3. Optionally cross-check by calling prove_reassembly with fragments
       and the original IR.
    """
    pass_name: str
    fragment_ir_hash: str
    jit_code_hash: str
    equivalent: bool
    solver_time_ms: float
    counterexample: Optional[dict] = None
    timestamp: str = ""
    proof_hash: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if not self.proof_hash:
            raw = f"{self.pass_name}:{self.fragment_ir_hash}:{self.jit_code_hash}:{self.equivalent}:{self.solver_time_ms}"
            self.proof_hash = hashlib.sha256(raw.encode()).hexdigest()[:16]

    def to_certificate_dict(self) -> dict:
        return {
            "pass_name": self.pass_name,
            "input_hash": self.fragment_ir_hash,
            "output_hash": self.jit_code_hash,
            "equivalence_proof": {
                "equivalent": self.equivalent,
                "solver_time_ms": self.solver_time_ms,
                "counterexample": self.counterexample,
            },
            "duration_ms": self.solver_time_ms,
            "timestamp": self.timestamp,
            "validated": self.equivalent,
        }


# LA-757: the legacy left-to-right IR parser/renamers were
# removed rather than retained as a second, incorrect proof
# semantics.  compare_ir_programs is the only parser/proof
# front-end; direct callers of the deleted internals now fail
# closed with AttributeError instead of receiving wrong proofs.


class JITReassemblyProver:
    """
    JITReassemblyProver

    What is proven:
    For a fragment IR and its JIT output, every variable produces the same
    value for all inputs. Also proves that reassembling a set of fragments
    yields IR equivalent to the original.

    Why:
    JIT compilation is an integrity-critical pipeline stage. A divergence
    here breaks all downstream proofs.

    Assumptions:
    - IR is in SSA-like form with straight-line blocks.
    - Comparison is at IR level; native codegen is not verified.

    Limitations:
    - No loop/phi modeling across back-edges.
    - prove_reassembly approximates state via variable renaming; may miss
      structural reorderings that preserve semantics.

    Verification Path:
    prove_fragment(ir, jit) -> JITProof.equivalent
    """
    def __init__(self, timeout_ms: int = 30000):
        self.timeout_ms = timeout_ms
        self.proofs: list[JITProof] = []

    def prove_fragment(self, fragment_ir: str, jit_code: str) -> JITProof:
        """
        Prove the JIT output is equivalent to the fragment IR.

        Security-critical path:
        Both snippets are parsed with the shared precedence-correct IR
        front-end.  Free inputs retain their original names across the two
        programs; the solver searches for any input where the observable
        outputs differ.  UNSAT proves equality.
        """

        start = time.time()
        ir_hash = hashlib.sha256(fragment_ir.encode()).hexdigest()[:16]
        jit_hash = hashlib.sha256(jit_code.encode()).hexdigest()[:16]

        try:
            comparison = compare_ir_programs(fragment_ir, jit_code, self.timeout_ms)
        except Exception as e:
            elapsed = (time.time() - start) * 1000
            proof = JITProof(
                pass_name="jit_fragment",
                fragment_ir_hash=ir_hash,
                jit_code_hash=jit_hash,
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample={"error": str(e)},
            )
            self.proofs.append(proof)
            return proof

        elapsed = (time.time() - start) * 1000
        proof = JITProof(
            pass_name="jit_fragment",
            fragment_ir_hash=ir_hash,
            jit_code_hash=jit_hash,
            equivalent=comparison.equivalent,
            solver_time_ms=elapsed,
            counterexample=comparison.counterexample,
        )
        self.proofs.append(proof)
        return proof

    def prove_reassembly(self, fragments: list[str], original_ir: str) -> JITProof:
        """
        Prove that reassembling fragment IRs yields output equivalent to the
        original IR.

        Fragments are concatenated in the supplied order and compared as one
        straight-line program.  Observable outputs (or the final definition in
        legacy ret-less snippets) are compared over shared free inputs.
        """

        start = time.time()
        combined_frag_hash = hashlib.sha256("|".join(fragments).encode()).hexdigest()[:16]
        orig_hash = hashlib.sha256(original_ir.encode()).hexdigest()[:16]

        try:
            frag_combined = "\n".join(fragments)
            comparison = compare_ir_programs(frag_combined, original_ir, self.timeout_ms)
        except Exception as e:
            elapsed = (time.time() - start) * 1000
            proof = JITProof(
                pass_name="jit_reassembly",
                fragment_ir_hash=combined_frag_hash,
                jit_code_hash=orig_hash,
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample={"error": str(e)},
            )
            self.proofs.append(proof)
            return proof

        elapsed = (time.time() - start) * 1000
        proof = JITProof(
            pass_name="jit_reassembly",
            fragment_ir_hash=combined_frag_hash,
            jit_code_hash=orig_hash,
            equivalent=comparison.equivalent,
            solver_time_ms=elapsed,
            counterexample=comparison.counterexample,
        )
        self.proofs.append(proof)
        return proof
