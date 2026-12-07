"""LA-718 regression pins: IR-to-LLVM extraction coverage honesty."""
import sys

sys.path.insert(0, ".")
from scripts.preservation.stage_ir_llvm import check_ir_llvm
from irgen.compile import compile_py_to_ir
from llvmgen.lower import lower_ir_to_llvm

SRC = "def f(x):\n    return x + 1\n"


def _llvm():
    ir_module = compile_py_to_ir(SRC)
    return ir_module, lower_ir_to_llvm(str(ir_module))


def test_la718_coverage_metadata_present():
    ir_module, llvm = _llvm()
    r = check_ir_llvm(ir_module, llvm)
    cov = (r.counterexample or {}).get("extraction_coverage", {})
    assert cov.get("modeled_instructions") == cov.get("total_instructions")
    assert cov.get("unsupported_opcodes") == {}


def test_la718_full_coverage_not_degraded():
    ir_module, llvm = _llvm()
    r = check_ir_llvm(ir_module, llvm)
    assert "failure_kind" not in (r.counterexample or {})


def test_la718_unsupported_opcodes_degrade_verdict():
    ir_module, llvm = _llvm()
    bad = llvm.replace("ret i32 %2", "call i32 @sideeffect()\n  ret i32 %2")
    r = check_ir_llvm(ir_module, bad)
    cov = (r.counterexample or {}).get("extraction_coverage", {})
    assert "call" in cov.get("unsupported_opcodes", {})
    assert not r.passed
    assert (r.counterexample or {}).get("failure_kind") == "partial_extraction_unverified"


def test_la718_semantic_discrimination_real():
    # extraction carries real semantics: x+1 vs x+2 must not equate
    from scripts.z3_optional import z3  # noqa: F401 -- z3 presence guard
    from scripts.preservation.stage_ir_llvm import _parse_llvm_ir_smt
    from scripts.validation.equivalence import EquivalenceChecker
    _, llvm = _llvm()
    f1, in1, out1 = _parse_llvm_ir_smt(llvm, {})
    llvm2 = llvm.replace("add i32 %1, 1", "add i32 %1, 2")
    f2, _, out2 = _parse_llvm_ir_smt(llvm2, {})
    r = EquivalenceChecker(timeout_ms=5000).check_with_formulas(
        f1, f2, out1, out2, in1)
    assert not r.equivalent
