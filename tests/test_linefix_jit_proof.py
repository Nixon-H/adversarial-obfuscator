"""LA-755/756 regression pins: JIT proof scope honesty, stable hashes."""
import copy
import sys

sys.path.insert(0, ".")
from scripts.proofs.jit_reassembly import JITProof


def test_la756_hash_stable_full_length():
    p = JITProof(pass_name="t", fragment_ir_hash="a" * 64, jit_code_hash="b" * 64,
                 equivalent=True, solver_time_ms=5.0)
    h1 = p.proof_hash
    p2 = copy.deepcopy(p)
    p2.solver_time_ms = 999.0
    p2.proof_hash = ""
    p2.__post_init__()
    assert h1 == p2.proof_hash
    assert len(h1) == 64


def test_la756_no_truncated_hashes():
    src = open("scripts/proofs/jit_reassembly.py").read()
    assert "hexdigest()[:16]" not in src


def test_la755_scope_in_certificate():
    p = JITProof(pass_name="jit_reassembly", fragment_ir_hash="a" * 64,
                 jit_code_hash="b" * 64, equivalent=True, solver_time_ms=5.0)
    cert = p.to_certificate_dict()
    assert "proof_scope" in cert
    assert cert["jit_artifact_correctness_evidence"] is False
    assert "textual_straightline" in cert["proof_scope"]


def test_la755_no_walltime_in_hash_content():
    src = open("scripts/proofs/jit_reassembly.py").read()
    region = src.split("canonical = ")[1].split("sha256")[0]
    assert "solver_time_ms" not in region
