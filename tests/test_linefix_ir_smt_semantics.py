"""LA-751/752/753 regression pins: signedness, contract provenance, hash stability."""
import copy
import sys

sys.path.insert(0, ".")
import z3
from scripts.proofs import ir_smt as M
from scripts.proofs.ir_smt import compare_ir_programs
from scripts.proofs.mutation_safety import MutationProof


def _eval_op(op, lv, rv):
    cls = [getattr(M, c) for c in dir(M) if isinstance(getattr(M, c), type) and hasattr(getattr(M, c), "_apply")]
    apply = cls[0]._apply
    l = z3.BitVecVal(lv & (2**64 - 1), 64)
    r = z3.BitVecVal(rv & (2**64 - 1), 64)
    return z3.simplify(apply(op, l, r)).as_signed_long()


def test_la751_floor_division_matches_python():
    for lv, rv in [(7, 2), (-7, 2), (7, -2), (-7, -2), (-6, 3)]:
        assert _eval_op("//", lv, rv) == lv // rv


def test_la751_python_modulo_matches():
    for lv, rv in [(7, 2), (-7, 2), (7, -2), (-7, -2)]:
        assert _eval_op("%", lv, rv) == lv % rv


def test_la751_arithmetic_shift():
    assert _eval_op(">>", -8, 1) == (-8 >> 1)


def test_la751_no_unsigned_ops_in_apply():
    src = open("scripts/proofs/ir_smt.py").read()
    region = src.split("def _apply")[1].split("raise IRParseError")[0]
    # scan live code only -- the docstring names the pre-fix ops in prose
    live = "\n".join(
        l for l in region.splitlines()
        if l.strip().startswith(("return", "if ", "q =", "rem =", "signs", "inexact", "floor"))
    )
    assert "z3.UDiv(" not in live and "z3.URem(" not in live and "z3.LShR(" not in live


def test_la752_contract_provenance_surfaced():
    r = compare_ir_programs("func @f\n%x = %a + 1\nret %x", "func @f\n%x = %a + 1", 1000)
    assert r.output_contract_inferred
    assert r.output_contract_mismatch


def test_la752_explicit_contracts_clean():
    r = compare_ir_programs("func @f\n%x = %a + 1\nret %x", "func @f\n%x = %a + 1\nret %x", 1000)
    assert not r.output_contract_inferred
    assert not r.output_contract_mismatch


def test_la753_hash_stable_full_length():
    p = MutationProof(pass_name="t", original_hash="a" * 64, mutated_hash="b" * 64,
                      equivalent=False, solver_time_ms=10.0)
    h1 = p.proof_hash
    p2 = copy.deepcopy(p)
    p2.solver_time_ms = 999.0
    p2.proof_hash = ""
    p2.__post_init__()
    assert h1 == p2.proof_hash
    assert len(h1) == 64


def test_la753_no_truncated_hashes():
    src = open("scripts/proofs/mutation_safety.py").read()
    assert "hexdigest()[:16]" not in src
