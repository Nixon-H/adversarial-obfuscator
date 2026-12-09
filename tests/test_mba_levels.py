"""Fixed-maximum MBA strength regression tests."""

import ast
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from obfuscator.core.transforms import InstructionSubstitutor

SRC = """def f(a, b):
    x = 3 + 5
    y = 10 - 4
    z = x * 2
    w = 7 + 8
    v = 20 - 6
    return x + y + z + w + v
"""


def _exec(src):
    ns = {}
    exec(compile(src, "<t>", "exec"), ns)
    return ns


def _transform(src, seed):
    random.seed(seed)
    tree = ast.parse(src)
    sub = InstructionSubstitutor()
    out = sub.visit(tree)
    ast.fix_missing_locations(out)
    return ast.unparse(out), sub


def test_default_is_fixed_maximum_level3():
    sub = InstructionSubstitutor()
    assert sub.level == 3
    assert InstructionSubstitutor.MBA_LEVELS == (3,)


def test_submaximum_and_invalid_levels_raise():
    for level in (0, 1, 2, 9, True):
        with pytest.raises(ValueError):
            InstructionSubstitutor(level=level)


def test_maximum_output_parses_and_preserves_semantics():
    for seed in (1, 2, 3):
        code, _ = _transform(SRC, seed)
        compile(code, "<t>", "exec")
        ns_orig = _exec(SRC)
        ns_new = _exec(code)
        assert ns_orig["f"](3, 4) == ns_new["f"](3, 4)
        assert ns_orig["f"](0, 0) == ns_new["f"](0, 0)


def test_maximum_level_wired_from_options():
    from obfuscator.core.sources import apply_ast_mutation

    src = "def f():\n    x = 3 + 5\n    return x\n"
    out, _ = apply_ast_mutation(
        src, {"mba_subs": True, "mba_level": 3, "break_decompiler": False})
    compile(out, "<t>", "exec")
    for level in (1, 2, 9):
        with pytest.raises(ValueError):
            apply_ast_mutation(src, {"mba_subs": True, "mba_level": level})
