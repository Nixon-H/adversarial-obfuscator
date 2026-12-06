"""
verifier/independent_smt.py

Purpose:
Verifier-local SMT re-verification of expression-bound equivalence proofs,
implemented directly on z3 -- the third-party solver -- with no import of
producer proof logic.

Security Relevance:
LA-1023: optional re-verification previously imported
scripts.proofs.proof_carrying, the producer's own proof machinery.  A
compromised pipeline could then make "re-verification" return True
unconditionally, and the verifier's independence claim was void.  This
module re-executes the equivalence query from first principles: the
certificate supplies only DATA (the two recorded S-expressions, input
names, bit-width), and every semantic decision -- how the query is built,
what verdict means equivalence -- is made here.

Semantics (the agreed proof protocol, reimplemented):
A certificate is expression-bound evidence of equivalence when the query
``(assert (not (= original_expr transformed_expr)))`` over the declared
inputs is UNSAT -- no input distinguishes the two expressions.  SAT,
unknown, solver errors, parse errors, and missing bindings are all
fail-closed False.

Dependencies:
- z3 (third-party solver; imported lazily so the verifier runs without it
  when re-verification is not requested)
"""
from __future__ import annotations

import re

_SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def reverify_equivalence(proof_payload: dict, timeout_ms: int = 30000) -> bool:
    """Re-run the expression-bound equivalence query independently.

    Inputs:
    proof_payload -- dict carrying original_expr, transformed_expr,
        input_names, input_size (the certificate's bound evidence data)
    timeout_ms -- solver timeout

    Outputs:
    True only when the disequality query is UNSAT (expressions equivalent);
    False in every other case, including malformed input.
    """
    if not isinstance(proof_payload, dict):
        return False
    orig_s = proof_payload.get("original_expr")
    trans_s = proof_payload.get("transformed_expr")
    names = proof_payload.get("input_names") or []
    size = proof_payload.get("input_size") or 0
    if not orig_s or not trans_s or not names or not isinstance(size, int) or size <= 0:
        return False
    if not isinstance(orig_s, str) or not isinstance(trans_s, str):
        return False
    try:
        import z3
    except ImportError:
        return False
    try:
        # Only real SMT symbols get declarations.  A constant input
        # stringifies to a numeral, and `(declare-fun 5 ...)` is a parse
        # error -- constant-bearing certificates are still verifiable
        # because the numeral needs no declaration.
        symbols = [n for n in dict.fromkeys(names)
                   if isinstance(n, str) and _SYMBOL_RE.match(n)]
        decls = "".join(
            f"(declare-fun {n} () (_ BitVec {size}))\n" for n in symbols)
        query = f"(assert (not (= {orig_s} {trans_s})))\n"
        solver = z3.Solver()
        solver.set("timeout", timeout_ms)
        for assertion in z3.parse_smt2_string(decls + query):
            solver.add(assertion)
        return solver.check() == z3.unsat
    except Exception:
        # Parse errors, solver errors, z3 unknown-as-exception: all
        # fail-closed.  A proof the verifier cannot re-execute is not
        # evidence of equivalence.
        return False
