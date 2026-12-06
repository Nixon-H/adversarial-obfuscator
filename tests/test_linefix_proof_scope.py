"""LA-744/LA-747: proof-scope honesty.

LA-744: semantic-preservation proof covers a tiny subset (integer
BitVecs, conditionals, single assignment) while positioned as
pipeline-wide correctness evidence.  LA-747: fragment-chain proof
compares invented sum-vs-XOR compositions, not execution semantics.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_preservation_proof_scope_labeled():
    src = open(ROOT + "/scripts/proofs/semantic_preservation.py", encoding="utf-8").read()
    assert "proof_scope" in src
    assert "not_full_python" in src
    assert '"pipeline_wide_evidence": False' in src


def test_preservation_proof_runs():
    """Positive control: the prover still proves within its subset."""
    from scripts.proofs.semantic_preservation import SemanticPreservationProver
    p = SemanticPreservationProver(timeout_ms=5000)
    proof = p.prove_equivalence(
        "def f(x):\n    return x + 1\n",
        "def f(x):\n    return x + 1\n", "w")
    assert proof.equivalent, "identical sources must still prove equivalent"


def test_fragment_chain_honest_docstring():
    src = open(ROOT + "/scripts/proofs/fragment_safety.py", encoding="utf-8").read()
    assert "invented abstract compositions" in src
    assert "abstract_sum_vs_xor_not_execution_semantics" in src


def test_fragment_proof_carries_model_label():
    from scripts.proofs.fragment_safety import FragmentProof
    fp = FragmentProof(pass_name="t", fragment_ids=[], equivalent=True, solver_time_ms=0.0)
    d = fp.to_certificate_dict() if hasattr(fp, "to_certificate_dict") else {}
    assert d.get("composition_model") == "abstract_sum_vs_xor_not_execution_semantics", \
        "proof consumers must see these are not execution semantics"
