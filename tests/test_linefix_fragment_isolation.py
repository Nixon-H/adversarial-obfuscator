"""LA-749/750 regression pins: fragment isolation honesty, stable proof hashes."""
import copy
import sys

sys.path.insert(0, ".")
import z3
from scripts.proofs.fragment_safety import FragmentSafetyProver, Fragment


def _frag(fid, constraint):
    x = z3.BitVec("x", 64)
    return Fragment(id=fid, output_vars={"out"}, expression=x + 1, constraint=constraint)


def test_la750_hash_stable_across_walltime():
    p = FragmentSafetyProver(timeout_ms=1000)
    x = z3.BitVec("x", 64)
    pr1 = p.prove_fragment_isolation(_frag("f1", x + 1 > 0))
    pr2 = copy.deepcopy(pr1)
    pr2.solver_time_ms = pr1.solver_time_ms + 9999
    pr2.proof_hash = ""
    pr2.__post_init__()
    assert pr1.proof_hash == pr2.proof_hash, "wall time must not enter proof identity"


def test_la750_hash_binds_content():
    src = open("scripts/proofs/fragment_safety.py").read()
    region = src.split("canonical = ")[1].split("sha256")[0]
    assert "satisfiable" in region and "counterexample" in region


def test_la749_contradiction_still_detected():
    p = FragmentSafetyProver(timeout_ms=1000)
    x = z3.BitVec("x", 64)
    bad = Fragment(id="f2", output_vars={"out"}, expression=x + 1,
                   constraint=z3.And(x > 5, x < 2))
    pr = p.prove_fragment_isolation(bad)
    assert pr.satisfiable is False


def test_la749_vacuous_free_output_binding_removed():
    src = open("scripts/proofs/fragment_safety.py").read()
    assert "iso_out_" not in src
    assert "output_vars[v] == fragment.expression" not in src


def test_la749_honest_scope_documented():
    src = open("scripts/proofs/fragment_safety.py").read()
    assert "NOT an isolation or security proof" in src
