"""LA-715/LA-716: LLVM-to-VM verification honesty.

LA-715: control flow/phi/memory/calls were silently unmodeled while
emitting vacuous-True formulas.  Now unsupported constructs refuse
verification.  LA-716: test vectors hard-coded a+b expectations for
every function.  Now derived from LLVM semantics via concrete
evaluation of the same SSA subset.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_vectors_derived_from_semantics():
    from scripts.preservation.stage_llvm_vm import generate_test_vectors
    mul_ir = "define i64 @mul(i64 %a, i64 %b) {\n  %1 = mul i64 %a, %b\n  ret i64 %1\n}"
    v = generate_test_vectors(count=6, llvm_ir=mul_ir)
    MASK = (1 << 64) - 1
    assert all(exp == (inp[0] * inp[1]) & MASK for inp, exp in v), \
        "hard-coded addition vectors validated the wrong function -- that was LA-716"


def test_evaluator_handles_subtraction():
    from scripts.preservation.stage_llvm_vm import evaluate_llvm_ssa
    sub_ir = "define i64 @sub(i64 %a, i64 %b) {\n  %1 = sub i64 %a, %b\n  ret i64 %1\n}"
    assert evaluate_llvm_ssa(sub_ir, [10, 3]) == 7


def test_control_flow_refused():
    from scripts.preservation.stage_llvm_vm import _parse_llvm_to_z3
    branch_ir = "define i64 @f(i64 %a) {\n  br label %x\nx:\n  ret i64 %a\n}"
    try:
        _parse_llvm_to_z3(branch_ir)
        raise AssertionError("control flow must refuse verification -- vacuous modeling was LA-715")
    except ValueError as e:
        assert "unsupported" in str(e) or "refusing" in str(e)


def test_vacuous_output_refused():
    from scripts.preservation.stage_llvm_vm import _parse_llvm_to_z3
    noret_ir = "define i64 @f(i64 %a) {\n  %1 = add i64 %a, %a\n}"
    try:
        _parse_llvm_to_z3(noret_ir)
        raise AssertionError("missing return must refuse -- vacuous True was LA-715")
    except ValueError:
        pass


def test_verification_uses_derived_vectors():
    src = open(ROOT + "/scripts/preservation/stage_llvm_vm.py", encoding="utf-8").read()
    assert "generate_test_vectors(count=20, llvm_ir=llvm_ir)" in src
