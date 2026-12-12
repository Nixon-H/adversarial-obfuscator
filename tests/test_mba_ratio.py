"""Batch-4: MBA ratio check — level3 output size >= level1 (close INVESTIGATE).

The transformer (InstructionSubstitutor) takes no seed argument; it uses the
global ``random`` module, so tests set ``random.seed`` for determinism.
"""

import ast
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.transforms import InstructionSubstitutor

SRC = """def f(a, b):
    x = 3 + 5
    y = 10 - 4
    z = x * 2
    w = 7 + 8
    v = 20 - 6
    return x + y + z + w + v
"""


def _transform(src, level, seed):
    random.seed(seed)
    tree = ast.parse(src)
    sub = InstructionSubstitutor(level=level)
    out = sub.visit(tree)
    ast.fix_missing_locations(out)
    return ast.unparse(out)


def test_submaximum_mba_levels_fail_closed():
    # The level ladder is gone with the excision: 3 is the only valid
    # level, so the comparison contract becomes a rejection contract.
    import pytest
    for submaximum in (0, 1, 2):
        with pytest.raises(ValueError):
            _transform(SRC, level=submaximum, seed=1234)


def test_maximum_mba_level_fires_and_compiles():
    c3 = _transform(SRC, level=3, seed=1234)
    compile(c3, "<t>", "exec")
    assert len(c3) > len(SRC) * 2, "level-3 MBA substitution must fire"
