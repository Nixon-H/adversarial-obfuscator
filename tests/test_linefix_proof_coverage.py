"""LA-722/LA-725: proof-coverage honesty.

LA-722: missing denominators defaulted to coverage ratio 1.0 -- the
emptiest proof records scored as full coverage.  LA-725: proof
validity was constructor-success alone -- no proof method ever
invoked.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_zero_denominator_not_full_coverage():
    from scripts.proof_coverage.coverage import ProofCoverage
    from scripts.proof_coverage.aggregator import compute_overall_score
    pc = ProofCoverage(stage="llvm_vm")
    pc.has_proof = True
    pc.proof_validated = True
    pc.functions_total = 0
    pc.coverage_percent = 0.0
    empty = compute_overall_score({"llvm_vm": pc})
    pc2 = ProofCoverage(stage="llvm_vm")
    pc2.has_proof = True
    pc2.proof_validated = True
    pc2.functions_total = 10
    pc2.functions_covered = 10
    full = compute_overall_score({"llvm_vm": pc2})
    assert empty < full, "missing evidence must never outscore real coverage -- that was LA-722"


def test_constructor_only_not_valid():
    import tempfile
    import os
    td = tempfile.mkdtemp()
    with open(os.path.join(td, "fake_prover.py"), "w") as f:
        f.write("class FakeProver:\n    def __init__(self, timeout_ms=5000):\n        pass\n")
    sys.path.insert(0, td)
    try:
        from scripts.proof_coverage.inspector import check_proof_validity
        assert not check_proof_validity("fake_prover"), \
            "a bare constructor is not proof validity -- that was LA-725"
    finally:
        sys.path.remove(td)


def test_real_provers_validate():
    from scripts.proof_coverage.inspector import check_proof_validity
    assert check_proof_validity("scripts.proofs.vm_correctness"), \
        "positive control: real proof-method-bearing provers must validate"
    assert check_proof_validity("scripts.proofs.fragment_safety")


def test_validity_requires_proof_method():
    src = open(ROOT + "/scripts/proof_coverage/inspector.py", encoding="utf-8").read()
    assert 'm.startswith("prove")' in src
    assert "proof_methods" in src
