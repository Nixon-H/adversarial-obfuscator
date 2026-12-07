"""LA-577 regression pins: IR evolution must not reward corruption."""
import sys

sys.path.insert(0, ".")
from scripts.evolution.code_genome import IrCodeGenomeEvolver
from scripts.evolution.ir_genome import IrGenome, IrInstruction, IR_INSTRUCTIONS


def _mk(op, imm=0):
    return IrGenome(instructions=[IrInstruction(opcode=op, rd=1, rs1=2, rs2=3, imm=imm)])


def test_la577_identical_genome_zero_divergence():
    ev = IrCodeGenomeEvolver(seed=1)
    ops = list(IR_INSTRUCTIONS.values())
    orig = _mk(ops[0])
    assert ev.fitness_obfuscation_resistance(orig, orig) == 0.0


def test_la577_valid_mutation_positive_control():
    ev = IrCodeGenomeEvolver(seed=1)
    ops = list(IR_INSTRUCTIONS.values())
    orig = _mk(ops[0])
    mut = _mk(ops[min(1, len(ops) - 1)], imm=7)
    assert ev.fitness_obfuscation_resistance(mut, orig) > 0.0


def test_la577_empty_genome_zero():
    ev = IrCodeGenomeEvolver(seed=1)
    ops = list(IR_INSTRUCTIONS.values())
    assert ev.fitness_obfuscation_resistance(IrGenome(instructions=[]), _mk(ops[0])) == 0.0


def test_la577_honest_metric_scope_documented():
    import inspect
    doc = inspect.getdoc(IrCodeGenomeEvolver.fitness_obfuscation_resistance)
    assert "not semantic" in doc or "no equivalence" in doc.lower(), \
        "the metric must document it is not a semantic-resistance measurement"
