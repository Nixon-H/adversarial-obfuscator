"""LA-764: execution trace encoding is a genuine transition relation.

Pre-state variables were constrained equal to next-state expressions
(a fixed-point system, contradictory on repeated writes -> trivially
UNSAT -> fabricated equivalence); operand bytes indexed register lists
unmasked (crash on bytes >= 16); the opcode table was a handwritten
copy diverged from the real ISA for everything past STORE.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_fresh_transition_variables():
    src = open(ROOT + "/scripts/proofs/vm_correctness.py", encoding="utf-8").read()
    assert 'self._mk_state(f"trace_ir_{step}")' in src, \
        "fixed-point constraints fabricated equivalence -- that was LA-764"
    assert "solver.add(self._state_eq(s_ir, ir_next))" not in src


def test_opcode_table_derived_from_real_isa():
    from scripts.proofs.vm_correctness import VM_OPCODES
    from vm.vm_isa import VMOpcode
    assert VM_OPCODES["HALT"] == VMOpcode.HALT == 36, \
        "handwritten table had HALT=0xFF -- a fantasy instruction set"
    assert VM_OPCODES["JMP"] == VMOpcode.JMP
    assert VM_OPCODES["CMP"] == VMOpcode.CMP


def test_wide_operand_bytes_masked():
    from scripts.proofs.vm_correctness import VMCorrectnessProver
    from vm.vm_isa import VMOpcode
    p = VMCorrectnessProver(timeout_ms=8000)
    proof = p.prove_execution_trace(
        bytes([VMOpcode.ADD, 0xFF, 0xFE, 0xFD, VMOpcode.HALT]), {})
    assert proof is not None, "operand bytes >= 16 must not crash (real interpreter masks)"


def test_genuine_traces_prove():
    """Positive control: consistent traces genuinely verify."""
    from scripts.proofs.vm_correctness import VMCorrectnessProver
    from vm.vm_isa import VMOpcode
    p = VMCorrectnessProver(timeout_ms=10000)
    assert p.prove_execution_trace(
        bytes([VMOpcode.NOP, VMOpcode.HALT]), {}).equivalent is True
    # repeated writes to one register: the contradiction-fabrication case
    bc = bytes([VMOpcode.ADD, 1, 2, 3, VMOpcode.ADD, 1, 1, 2, VMOpcode.HALT])
    proof = p.prove_execution_trace(bc, {"r2": 5, "r3": 7})
    assert proof.equivalent is True, \
        "with a real transition relation, consistent repeated writes prove"
