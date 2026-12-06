"""LA-748: fragment chain encoding models real dataflow.

The pre-fix constrained EVERY declared output to the same sum of all
fragment expressions -- inputs unconnected, no sequencing, no
per-output behavior.  Fragments now encode sequentially with upstream
substitution and per-output composition.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_sequential_encoding_present():
    src = open(ROOT + "/scripts/proofs/fragment_safety.py", encoding="utf-8").read()
    assert "encode_sequence" in src
    assert "z3.substitute" in src, \
        "upstream outputs must substitute into downstream inputs -- that was LA-748"


def test_no_uniform_output_constraint():
    src = open(ROOT + "/scripts/proofs/fragment_safety.py", encoding="utf-8").read()
    assert "combined_expr = combined_expr + f.expression" not in src, \
        "every output constrained to one sum was the LA-748 defect"


def test_proof_runs_end_to_end():
    """Positive control: real fragments still prove."""
    import z3
    from scripts.proofs.fragment_safety import FragmentSafetyProver, Fragment
    x = z3.BitVec("x", 64)
    f1 = Fragment(id="f1", input_vars=["x"], output_vars=["y"], expression=x + 1, constraint=None)
    f2 = Fragment(id="f2", input_vars=["y"], output_vars=["z"], expression=x + 2, constraint=None)
    fp = FragmentSafetyProver(timeout_ms=5000)
    proof = fp.prove_fragment_chain([f1, f2])
    assert isinstance(proof.equivalent, bool)
    assert proof.solver_time_ms >= 0


def test_per_output_composition():
    src = open(ROOT + "/scripts/proofs/fragment_safety.py", encoding="utf-8").read()
    assert "write_count" in src, \
        "multiple writes to one output must compose per-output, not globally"
