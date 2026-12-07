"""LA-578/LA-581 regression pins.

LA-578: diversity fitness uses a linear-time positional byte distance —
no quadratic-time/quadratic-memory Levenshtein DP per population pair —
while remaining a bounded, monotone diversity measure.
LA-581: IR encoding rejects out-of-range opcode/register/immediate
fields instead of silently wrapping them into different instructions.
"""

import time

import pytest

from scripts.evolution.code_genome import CodeGenome, CodeGenomeEvolver
from scripts.evolution.ir_genome import IrGenome, IrInstruction


def _genome(evolver, source):
    return evolver.parse_source(source)


# ---------- LA-578: linear-time diversity ----------

def test_positional_distance_exact_zero_and_bounded():
    d = CodeGenomeEvolver._positional_byte_distance
    assert d("abc", "abc") == 0, "identical strings must have distance zero"
    assert d("", "") == 0
    assert d("abc", "axc") == 1, "one positional substitution is distance 1"
    assert d("abc", "abcd") == 1, "pure length extension counts the length delta"
    assert d("abc", "xyz") == 3
    for a, b in [("abc", "axcd"), ("", "zz"), ("longstring", "longerstring")]:
        assert d(a, b) <= max(len(a.encode()), len(b.encode())), (
            "distance stays bounded by max byte length, preserving normalization"
        )


def test_diversity_semantics_preserved():
    evolver = CodeGenomeEvolver(seed=1)
    base = _genome(evolver, "x = 1\ny = x + 2\n")
    close = _genome(evolver, "x = 1\ny = x + 3\n")
    far = _genome(evolver, "alpha = 'completely different'\nbeta = alpha * 2\ngamma = len(beta) if hasattr(beta, '__len__') else 0\n")
    identical = _genome(evolver, "x = 1\ny = x + 2\n")

    assert evolver.fitness_diversity(base, []) == 0.5, "no population: neutral"
    assert evolver.fitness_diversity(base, [identical]) == 0.0, (
        "identical genome has zero diversity"
    )
    div_close = evolver.fitness_diversity(base, [close])
    div_far = evolver.fitness_diversity(base, [far])
    assert 0.0 <= div_close <= 1.0 and 0.0 <= div_far <= 1.0
    assert div_far > div_close, (
        "positive control: a more-different genome must score higher diversity"
    )


def test_diversity_population_scale_is_fast():
    """Behavioral witness for the complexity fix.

    The pre-fix full-matrix Levenshtein DP cost millions of Python-level
    inner-loop iterations per pair at this string size (well over a
    second per single pair, plus quadratic memory). 40 pairs of ~2 KB
    sources must now complete in a small fraction of a second.
    """
    evolver = CodeGenomeEvolver(seed=1)
    body = "\n".join(f"v{i} = {i} + v{i - 1}" for i in range(1, 60))
    base_src = "v0 = 0\n" + body + "\n"
    assert len(base_src) > 500
    base = _genome(evolver, base_src)
    others = []
    for k in range(40):
        mutated = base_src.replace("v5 =", f"w{k} =", 1)
        others.append(_genome(evolver, mutated))
    start = time.perf_counter()
    score = evolver.fitness_diversity(base, others)
    elapsed = time.perf_counter() - start
    assert 0.0 <= score <= 1.0
    assert elapsed < 1.0, (
        f"40 pairwise diversity comparisons took {elapsed:.2f}s — the "
        f"quadratic DP cost structure must not return"
    )


def test_end_to_end_evolution_positive_control():
    evolver = CodeGenomeEvolver(seed=7)
    best, fitness, history = evolver.evolve(
        "x = 1\ny = x + 2\n", generations=3, population_size=6)
    assert isinstance(best, CodeGenome)
    assert len(history) == 3
    assert 0.0 <= fitness <= 1.0


# ---------- LA-581: encoding validation ----------

def test_valid_boundary_fields_roundtrip_positive_control():
    instr = IrInstruction(opcode=0xFF, rd=255, rs1=255, rs2=255, imm=0xFFFF)
    encoded = instr.encode()
    decoded, offset = IrInstruction.decode(encoded)
    assert offset == 6
    assert (decoded.opcode, decoded.rd, decoded.rs1, decoded.rs2, decoded.imm) == (
        0xFF, 255, 255, 255, 0xFFFF), "in-range boundary values must roundtrip exactly"
    zero = IrInstruction(opcode=0, rd=0, rs1=0, rs2=0, imm=0)
    dec0, _ = IrInstruction.decode(zero.encode())
    assert (dec0.opcode, dec0.imm) == (0, 0)


def test_out_of_range_opcode_rejected_not_wrapped():
    # 0x101 & 0xFF == 0x01 ('add'): the exact silent-wrap trap.
    with pytest.raises(ValueError, match="opcode"):
        IrInstruction(opcode=0x101).encode()
    with pytest.raises(ValueError, match="opcode"):
        IrInstruction(opcode=256).encode()
    with pytest.raises(ValueError, match="opcode"):
        IrInstruction(opcode=-1).encode()


def test_out_of_range_registers_rejected_not_wrapped():
    with pytest.raises(ValueError, match="rd"):
        IrInstruction(opcode=1, rd=300).encode()
    with pytest.raises(ValueError, match="rs1"):
        IrInstruction(opcode=1, rs1=256).encode()
    with pytest.raises(ValueError, match="rs2"):
        IrInstruction(opcode=1, rs2=-5).encode()


def test_oversized_immediate_rejected_not_wrapped():
    with pytest.raises(ValueError, match="imm"):
        IrInstruction(opcode=1, imm=0x10000).encode()
    with pytest.raises(ValueError, match="imm"):
        IrInstruction(opcode=1, imm=-1).encode()
    with pytest.raises(ValueError, match="imm"):
        IrInstruction(opcode=1, imm=0x1FFFF).encode()


def test_non_integer_fields_rejected():
    with pytest.raises(TypeError):
        IrInstruction(opcode=1, imm=1.5).encode()
    with pytest.raises(TypeError):
        IrInstruction(opcode="add").encode()


def test_mutation_and_evolution_produce_encodable_instructions():
    """Positive control: the legitimate mutation path stays inside width,
    so validation never fires for honest use."""
    rng_state = 12345
    genome = IrGenome(instructions=[
        IrInstruction(opcode=0x01, rd=1, rs1=2, rs2=3, imm=100)])
    for _ in range(50):
        genome, rng_state = genome.mutate(rng_state + 1)
        encoded = genome.encode()  # must not raise
        decoded = IrGenome.decode(encoded)
        assert len(decoded.instructions) == len(genome.instructions)
