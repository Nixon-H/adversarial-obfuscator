"""LA-579/580 regression pins: strict IR decode and proportional crossover."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.evolution.ir_genome import IrGenome, IrInstruction, IR_INSTRUCTIONS

OPS = list(IR_INSTRUCTIONS.values())


def _mk(n):
    return IrGenome(instructions=[IrInstruction(opcode=OPS[0], rd=i % 16, rs1=0, rs2=0, imm=0) for i in range(n)])


def test_la579_exact_roundtrip_positive_control():
    g = _mk(2)
    assert len(IrGenome.decode(g.encode()).instructions) == 2


def test_la579_trailing_residue_refused():
    g = _mk(2)
    with pytest.raises(ValueError):
        IrGenome.decode(g.encode() + b"x")


def test_la580_unequal_crossover_both_parents_contribute():
    a, b = _mk(10), _mk(3)
    child = a.crossover(b, 7)
    assert len(child.instructions) > 0
    # the child must carry material from the shorter second parent --
    # pre-fix cuts beyond len(b) silently dropped everything after them
    assert any(i in b.instructions for i in child.instructions)


def test_la580_equal_length_crossover_positive_control():
    a, b = _mk(5), _mk(5)
    child = a.crossover(b, 2)
    assert len(child.instructions) == 5
