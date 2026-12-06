"""LA-763: VM model NOP/branch/operand semantics represent real execution.

NOP left PC unchanged (in reality the opcode byte read advances it);
JMP used fixed target 42; operands were fixed registers (1,2,3).
NOP now advances PC, JMP target is symbolic, and concrete trials rotate
distinct/aliased/flags-collision register assignments.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_nop_advances_pc():
    src = open(ROOT + "/scripts/proofs/vm_correctness.py", encoding="utf-8").read()
    nop_seg = src[src.find('elif opcode == "NOP"'):][:400]
    assert 's_before["pc"] + 1' in nop_seg, \
        "PC unchanged meant infinite re-execution -- that was LA-763"
    assert "ir_next = s_before" not in nop_seg


def test_jmp_target_symbolic():
    src = open(ROOT + "/scripts/proofs/vm_correctness.py", encoding="utf-8").read()
    assert "jmp_target_" in src, "fixed target 42 proved nothing about other targets"
    assert "target = 42" not in src


def test_operand_coverage_includes_aliasing():
    src = open(ROOT + "/scripts/proofs/vm_correctness.py", encoding="utf-8").read()
    assert "(3, 3)" in src, "fully-aliased dst==src is a distinct register-machine case"
    assert "REG_FLAGS" in src or "register 13" in src, \
        "the flags-register collision is genuine architecture semantics"


def test_all_opcodes_prove_with_coverage():
    """Positive control: widened coverage still proves genuine ops."""
    from scripts.proofs.vm_correctness import VMCorrectnessProver
    p = VMCorrectnessProver(timeout_ms=5000)
    for op in ("ADD", "SUB", "XOR", "AND", "OR", "NOP", "JMP"):
        assert p.prove_instruction(op).equivalent is True, f"{op} must still prove"
