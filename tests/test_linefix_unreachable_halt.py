"""LA-106 regression pins: IR `unreachable` must compile to a halting
primitive, never a fall-through NOP."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_halt_opcode_exists():
    from vm.vm_isa import VMOpcode
    assert VMOpcode.HALT == 36
    assert VMOpcode.LOGICAL_NAMES[36] == "HALT"


def test_unreachable_compiles_to_halt():
    src = open(os.path.join(REPO, "vm", "bytecode_compiler.py")).read()
    idx = src.index('if opcode == "unreachable":')
    block = src[idx:idx + 400]
    assert "VMOpcode.HALT" in block
    assert "VMOpcode.NOP" not in block, "NOP fall-through is the original defect"


def test_halt_halts_behaviorally():
    from vm.interpreter import VMInterpreter
    state = VMInterpreter(bytes([36, 14, 0, 42, 0])).run(10)
    assert state["halted"] is True
    assert state["regs"][0] == 0, "instruction after HALT executed — fall-through"


def test_operand_tables_cover_halt():
    from vm.ephemeral_isa import OPCODE_OPERAND_BYTES, _OPCODE_OPERAND_BYTES
    assert OPCODE_OPERAND_BYTES[36] == 0
    assert _OPCODE_OPERAND_BYTES[36] == 0
