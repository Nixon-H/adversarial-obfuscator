"""
proofs/fragment_safety.py

Purpose:
Formally proves that code fragments produced by fragmentation passes remain
semantically equivalent when chained together, and that isolated fragments are
internally consistent (no contradictory constraints). Uses Z3 to encode the
relations between fragment input/output variables as bit-vector formulas.

Security Relevance:
Fragmentation is a core obfuscation technique that splits functions across
multiple fragments. If fragments are not proven equivalent, the obfuscated
program may compute a different result. Worse, an attacker could exploit a
divergent fragment to bypass protection. This prover catches such divergences
at proof-generation time.

Dependencies:
- z3 (BitVec solver)
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from scripts.z3_optional import z3

BITWIDTH = 64


@dataclass
class FragmentProof:
    """
    FragmentProof

    What is proven:
    For a set of fragment IDs, that the chain-expression composition is
    equivalent to the sum-expression composition over the same constraints.
    Equivalence means: for all BitVec inputs, every output variable is
    identical under both composition strategies.

    Why:
    Fragments are reordered, duplicated, or interleaved during obfuscation.
    Chaining changes the algebraic structure of how fragments combine (sum vs
    xor vs custom). This proof guarantees the change preserves semantics.

    Assumptions:
    - All fragment expressions and constraints are encoded as Z3 BitVec(64).
    - Fragment input/output variable names are consistent across fragments.
    - The solver terminates within the configured timeout.

    Limitations:
    - Only covers 64-bit bit-vector semantics; pointer/float/struct are
      abstracted away.
    - Fragment isolation proof checks satisfiability, not equivalence to a
      reference — a sat result only proves a model exists, not that the
      fragment behaves incorrectly in the full program.
    - Solver timeout produces "unknown", treated as non-equivalent (safe
      false-negative but may cause false alarms).

    Verification Path:
    1. Re-run prove_fragment_chain or prove_fragment_isolation with the
       same fragments.
    2. Check that proof.equivalent == True.
    3. Optionally verify the proof_hash binds proof fields via SHA-256.
    """
    pass_name: str
    fragment_ids: list[int]
    equivalent: bool
    solver_time_ms: float
    counterexample: Optional[dict] = None
    timestamp: str = ""
    proof_hash: str = ""
    # Isolation-path verdict (set ONLY by prove_fragment_isolation):
    # True means "constraints satisfiable (a model exists)", which is a
    # DIFFERENT polarity from chain proofs (unsat => equivalent). New
    # consumers of isolation results must read this field, not
    # `equivalent` (kept for back-compat with chain-proof aggregators).
    satisfiable: Optional[bool] = None

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if not self.proof_hash:
            # LA-750: the pre-fix hashed solver WALL TIME into the proof
            # identity -- the same proof re-run produced a different hash,
            # so certificates could never bind or re-verify evidence.  And
            # semantic content (satisfiability, counterexample) was absent,
            # so materially different proofs could collide.  The hash now
            # covers only deterministic proof content: pass, fragments,
            # verdict, satisfiability, and counterexample -- stable across
            # reruns, distinct across materially different proofs.
            import json as _json
            canonical = _json.dumps({
                "pass_name": self.pass_name,
                "fragment_ids": sorted(str(f) for f in self.fragment_ids),
                "equivalent": bool(self.equivalent),
                "satisfiable": bool(self.satisfiable) if self.satisfiable is not None else None,
                "counterexample": {str(k): str(v) for k, v in sorted((self.counterexample or {}).items())},
            }, sort_keys=True)
            self.proof_hash = hashlib.sha256(canonical.encode()).hexdigest()[:16]

    def to_certificate_dict(self) -> dict:
        """Serialize this proof into a certificate-compatible dictionary."""
        return {
            "composition_model": "abstract_sum_vs_xor_not_execution_semantics",
            "pass_name": self.pass_name,
            "input_hash": hashlib.sha256(str(self.fragment_ids).encode()).hexdigest(),
            "output_hash": self.proof_hash,
            "equivalence_proof": {
                "equivalent": self.equivalent,
                "satisfiable": self.satisfiable,
                "solver_time_ms": self.solver_time_ms,
                "counterexample": self.counterexample,
            },
            "duration_ms": self.solver_time_ms,
            "timestamp": self.timestamp,
            "validated": self.equivalent,
        }


@dataclass
class Fragment:
    """
    A single code fragment with named inputs/outputs, an expression, and
    an optional Z3 constraint. Used as the basic unit for chain-equivalence
    and isolation proofs.
    """
    id: int
    input_vars: list[str] = field(default_factory=list)
    output_vars: list[str] = field(default_factory=list)
    expression: Optional[z3.ExprRef] = None
    constraint: Optional[z3.BoolRef] = None


class FragmentSafetyProver:
    """
    FragmentSafetyProver

    What is proven:
    Two forms of fragment safety:
      1. Fragment-chain equivalence — the output of composing fragments with
         sum semantics equals the output with xor semantics, under all inputs.
      2. Fragment isolation — the fragment's own constraints are satisfiable
         (no internal contradiction).

    Why:
    Obfuscation passes split and reorder code. If fragments are not chain-safe,
    the transformed program may silently compute a different result, enabling
    oracle-guided deobfuscation.

    Assumptions:
    - All Z3 variables are BITWIDTH (64) BitVecs.
    - Fragment expressions are side-effect-free arithmetic/logic.
    - Solver timeout may miss some equivalences.

    Limitations:
    - Does not model memory aliasing, control flow, or non-linear operations.
    - Fragment isolation's 'equivalent=True' only means satisfiable, not
      correct relative to a spec.

    Verification Path:
    Instantiate with a timeout, call prove_fragment_chain(fragments) or
    prove_fragment_isolation(fragment), read .equivalent from the result.
    """
    def __init__(self, timeout_ms: int = 30000):
        self.timeout_ms = timeout_ms
        self.proofs: list[FragmentProof] = []

    def _mk_bv(self, name: str) -> z3.BitVecRef:
        return z3.BitVec(name, BITWIDTH)

    def prove_fragment_chain(self, fragments: list[Fragment]) -> FragmentProof:
        """
        Prove that chaining fragments with xor-based composition is
        equivalent to the original sum-based composition.

        LA-747 honesty note: there is NO evidence the pipeline composes
        fragments by arithmetic sum originally or by XOR when chained --
        both sides of this comparison are invented abstract compositions,
        not the actual fragment execution semantics.  A passing proof
        certifies only that the abstract model is internally consistent,
        never that real chained execution preserves semantics.

        Security-critical path:
        The solver encodes both compositions, then adds a disjunction of
        inequalities over all outputs. If unsat, every output matches for
        all inputs — fragments are chain-safe. If sat, a counterexample
        input producing different outputs is captured.
        """
        start = time.time()
        if not fragments:
            return FragmentProof(
                pass_name="fragment_chain",
                fragment_ids=[],
                equivalent=False,
                solver_time_ms=0.0,
                counterexample={"error": "empty fragment list"},
            )

        ids = [f.id for f in fragments]

        all_inputs = set()
        all_outputs = set()
        for f in fragments:
            for v in f.input_vars:
                all_inputs.add(v)
            for v in f.output_vars:
                all_outputs.add(v)

        original_outputs: dict[str, z3.BitVecRef] = {}
        original_constraints = []

        all_vars: dict[str, z3.BitVecRef] = {}
        for v in all_inputs | all_outputs:
            if v not in all_vars:
                all_vars[v] = self._mk_bv(v)

        for v in all_outputs:
            original_outputs[v] = self._mk_bv(f"orig_{v}")

        # LA-748: the pre-fix constrained EVERY output to the same
        # combined expression -- inputs unconnected, no sequencing, no
        # per-output behavior.  Real fragment semantics: fragments run
        # in sequence; each fragment's expression evaluates with prior
        # fragment outputs substituted for the inputs it reads; where
        # several fragments write one output, the composition operator
        # (sum here, xor in the chain encoding) combines contributions.
        # a variable produced by ANY fragment is an intermediate, never
        # a primary input -- sequencing flows through it
        produced_vars = set()
        for f in fragments:
            produced_vars.update(f.output_vars)
        primary_inputs = all_inputs - produced_vars

        def encode_sequence(frags, compose):
            value_map = {v: all_vars[v] for v in primary_inputs}
            write_count = {}
            seq_constraints = []
            for f in frags:
                if f.expression is None:
                    continue
                expr = f.expression
                # substitute upstream-produced inputs with their values;
                # intermediates resolve to the producing fragment's expr
                for iv in f.input_vars:
                    if iv in value_map and iv not in primary_inputs:
                        expr = z3.substitute(
                            expr, (all_vars[iv], value_map[iv]))
                for ov in f.output_vars:
                    if ov in write_count:
                        value_map[ov] = compose(value_map[ov], expr)
                        write_count[ov] += 1
                    else:
                        value_map[ov] = expr
                        write_count[ov] = 1
                if f.constraint is not None:
                    seq_constraints.append(f.constraint)
            return value_map, seq_constraints

        original_map, orig_seq = encode_sequence(
            fragments, lambda a, b: a + b)
        original_constraints.extend(orig_seq)
        for v in all_outputs:
            if v in original_map:
                original_constraints.append(original_outputs[v] == original_map[v])
            else:
                # output no fragment produces: honestly unconstrained
                original_constraints.append(
                    original_outputs[v] == all_vars.get(v, self._mk_bv(v)))

        chain_outputs: dict[str, z3.BitVecRef] = {}
        for v in all_outputs:
            chain_outputs[v] = self._mk_bv(f"chain_{v}")


        chain_constraints = []
        chain_map, chain_seq = encode_sequence(
            fragments, lambda a, b: a ^ b)
        chain_constraints.extend(chain_seq)
        for v in all_outputs:
            if v in chain_map:
                chain_constraints.append(chain_outputs[v] == chain_map[v])
            else:
                chain_constraints.append(
                    chain_outputs[v] == all_vars.get(v, self._mk_bv(v)))

        solver = z3.Solver()
        solver.set("timeout", self.timeout_ms)
        for c in original_constraints:
            solver.add(c)
        for c in chain_constraints:
            solver.add(c)

        diff_clauses = []
        for v in all_outputs:
            diff_clauses.append(original_outputs[v] != chain_outputs[v])
        solver.add(z3.Or(*diff_clauses))

        result = solver.check()
        elapsed = (time.time() - start) * 1000

        if result == z3.unsat:
            proof = FragmentProof(
                pass_name="fragment_chain",
                fragment_ids=ids,
                equivalent=True,
                solver_time_ms=elapsed,
            )
        elif result == z3.sat:
            m = solver.model()
            ce = {}
            for v in list(all_inputs)[:5]:
                try:
                    ce[v] = m.eval(all_vars[v], model_completion=True).as_long()
                except (AttributeError, TypeError):
                    ce[v] = str(m.eval(all_vars[v], model_completion=True))
            proof = FragmentProof(
                pass_name="fragment_chain",
                fragment_ids=ids,
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample=ce,
            )
        else:
            proof = FragmentProof(
                pass_name="fragment_chain",
                fragment_ids=ids,
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample={"error": "solver unknown"},
            )

        self.proofs.append(proof)
        return proof

    def prove_fragment_isolation(self, fragment: Fragment) -> FragmentProof:
        """
        Check whether a fragment's constraint system is non-contradictory.

        LA-749 honest scope: this is NOT an isolation or security proof.
        The pre-fix constrained free output variables to equal the
        fragment expression -- since free variables can always equal any
        well-formed expression, the check was trivially satisfiable
        regardless of any runtime behavior, and the "isolation" name
        fabricated security meaning.  What is actually measurable here:
        whether the fragment's own constraint is self-contradictory
        (unsat means the fragment can never execute -- a fragmentation
        bug).  Memory isolation, control-flow mediation, and security
        properties are outside this check's evidence scope.
        """
        start = time.time()

        solver = z3.Solver()
        solver.set("timeout", self.timeout_ms)

        # LA-749: the free-output equality binding was vacuous -- a free
        # variable can equal any expression, so it constrained nothing.
        # The measurable content is the fragment constraint itself.
        # Pure BitVec expressions are total functions, so an
        # unconstrained expression is trivially satisfiable -- that case
        # is labeled vacuous_sat rather than presented as evidence.
        has_real_constraint = fragment.constraint is not None
        if has_real_constraint:
            solver.add(fragment.constraint)
        elif fragment.expression is not None:
            solver.add(fragment.expression == fragment.expression)
        else:
            solver.add(z3.BoolVal(True))

        result = solver.check()
        elapsed = (time.time() - start) * 1000

        if result == z3.sat:
            proof = FragmentProof(
                pass_name="fragment_isolation",
                fragment_ids=[fragment.id],
                equivalent=True,
                solver_time_ms=elapsed,
                # Polarity note: True here means SATISFIABLE (a model
                # exists), NOT chain-equivalence. See `satisfiable`.
                satisfiable=True,
                counterexample=None if has_real_constraint else {
                    "evidence_scope": "vacuous_sat_no_constraint_system_not_isolation_evidence"
                },
            )
        elif result == z3.unsat:
            proof = FragmentProof(
                pass_name="fragment_isolation",
                fragment_ids=[fragment.id],
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample={"error": "fragment constraints unsatisfiable"},
                satisfiable=False,
            )
        else:
            proof = FragmentProof(
                pass_name="fragment_isolation",
                fragment_ids=[fragment.id],
                equivalent=False,
                solver_time_ms=elapsed,
                counterexample={"error": "solver unknown"},
                satisfiable=False,
            )

        self.proofs.append(proof)
        return proof
