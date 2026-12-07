"""LA-759 regression pins: constraint-complete certificate re-verification."""
import copy
import sys

sys.path.insert(0, ".")
import z3
from scripts.proofs.proof_carrying import ProofCarryingObfuscator


def _pco():
    import inspect
    sig = list(inspect.signature(ProofCarryingObfuscator.__init__).parameters)
    return ProofCarryingObfuscator() if len(sig) == 1 else ProofCarryingObfuscator(timeout_ms=2000)


def test_la759_formula_constrained_cert_verifies():
    pco = _pco()
    x = z3.BitVec("x", 64)
    cert = pco.prove_equivalence("t", x + 0, x, [x],
                                 original_formula=x > 0, transformed_formula=x > 0)
    assert pco.verify_certificate(cert)


def test_la759_formulas_persisted():
    pco = _pco()
    x = z3.BitVec("x", 64)
    cert = pco.prove_equivalence("t", x + 0, x, [x], original_formula=x > 0)
    assert cert.proof_json.get("original_formula_sexpr")


def test_la759_tampered_expr_rejected():
    pco = _pco()
    x = z3.BitVec("x", 64)
    cert = pco.prove_equivalence("t", x + 0, x, [x])
    bad = copy.deepcopy(cert)
    bad.proof_json["transformed_expr"] = (x + 1).sexpr()
    assert not pco.verify_certificate(bad)


def test_la759_constraint_free_still_verifies():
    pco = _pco()
    x = z3.BitVec("x", 64)
    cert = pco.prove_equivalence("t", x + 0, x, [x])
    assert pco.verify_certificate(cert)
