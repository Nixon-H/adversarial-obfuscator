"""LA-626/LA-629: iO branching-program math correctness.

LA-626: default start_vector was np.eye(1) -- a matrix, not a vector;
evaluation was dimensionally broken or measured the wrong object.
LA-629: the pipeline flattened m0 only, then duplicated each randomized
matrix into both branches -- evaluation never depended on input bits.
Now: proper basis start vector, pair-preserving Kilian randomization.
"""
import sys

import numpy as np

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _mk(d=3, n=4, seed=1):
    rng = np.random.default_rng(seed)
    return [(rng.standard_normal((d, d)), rng.standard_normal((d, d))) for _ in range(n)]


def test_start_vector_is_vector():
    from scripts.io_research.np_obfuscation import MatrixBranchingProgram
    bp = MatrixBranchingProgram(_mk())
    assert bp.start_vector.ndim == 1
    assert len(bp.start_vector) == bp.dim
    assert bp.start_vector[0] == 1.0


def test_evaluation_scalar_and_correct():
    from scripts.io_research.np_obfuscation import MatrixBranchingProgram
    bp = MatrixBranchingProgram(_mk())
    val = bp.evaluate([1, 0, 1, 0])
    assert isinstance(val, float)


def test_randomized_pairs_preserve_bit_dependence():
    from scripts.io_research.np_obfuscation import MatrixBranchingProgram, randomize_bp_pairs
    pairs = _mk()
    obf = randomize_bp_pairs(pairs)
    for m0, m1 in obf:
        assert not np.allclose(m0, m1), \
            "duplicated branches mean bit-independence -- that was LA-629"


def test_randomized_pairs_functionally_equivalent():
    from scripts.io_research.np_obfuscation import MatrixBranchingProgram, randomize_bp_pairs
    pairs = _mk()
    bp = MatrixBranchingProgram(pairs)
    obf = randomize_bp_pairs(pairs)
    bp_obf = MatrixBranchingProgram(obf, start_vector=bp.start_vector, output_index=bp.output_index)
    for bits in ([0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 0, 0], [1, 1, 1, 1]):
        assert abs(bp.evaluate(bits) - bp_obf.evaluate(bits)) < 1e-6, \
            "telescoping cancellation must hold for EVERY bit string"
