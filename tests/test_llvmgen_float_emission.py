"""llvmgen float emission validity, verified against llc.

Two defects shared one root misunderstanding: operands of arithmetic
instructions do not carry their own type in LLVM.  `_typed_operand`
wrapped float constants (`fadd double double 1.5` -- "expected value
token"), and icmp was emitted for double-typed comparisons even though
icmp is integer-only (`icmp slt double` -- invalid).
"""

from llvmgen.lower import lower_ir_to_llvm


def test_float_constant_arithmetic_operand_is_not_double_typed():
    ir = """module @m
  func @entry() {
    entry:
      %2 = sitofp i32 2 to double
      %3 = add double 1.5, %2
      ret void
  }
"""
    out = lower_ir_to_llvm(ir)
    assert "double double" not in out
    assert "fadd double 1.5" in out


def test_double_comparison_emits_fcmp():
    ir = """module @m
  func @entry() {
    entry:
      %2 = lt double %1, 1.5
      ret void
  }
"""
    out = lower_ir_to_llvm(ir)
    assert "fcmp olt double" in out
    assert "icmp slt double" not in out


def test_integer_comparison_still_emits_icmp():
    ir = """module @m
  func @entry() {
    entry:
      %2 = lt i32 %1, 5
      ret void
  }
"""
    out = lower_ir_to_llvm(ir)
    assert "icmp slt i32" in out
    assert "fcmp" not in out
