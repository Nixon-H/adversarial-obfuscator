"""Emitter output must always be strict-compilable by the IR stage.

The post-test build step in CI compiles the fully mutated payload through
``python -m irgen`` in strict mode.  Nothing in the pytest suite exercised
that integration, so emitter constructs the IR cannot represent surfaced
only as nondeterministic CI failures -- the ``names: args`` strict failure
of 2026-12-03 reached the matrix because the temporal-redundancy wrapper's
survival depends on the random mutation draw.

This test pins the contract deterministically: a seeded pipeline run
(seed makes the mutation draw reproducible) must compile in strict mode.
It complements the unit-level compiler-contract tests in
test_irgen_strict_param_binding.py, which pin the individual binding
rules this integration test exercises end to end.
"""
import ast

from irgen.compile import compile_py_to_ir
from obfuscator.core.pipeline import build_pipeline

_PAYLOAD = '''
def pure_add(a, b):
    return a + b

def pure_square(x):
    return x * x

def main():
    total = 0
    for i in range(4):
        total += pure_add(i, i) + pure_square(i)
    return total

if __name__ == "__main__":
    main()
'''


def test_seeded_pipeline_output_compiles_in_strict_mode():
    # Several seeds: the mutation draw is seed-dependent, and the
    # strict-compilability contract must hold for every draw, not one.
    # cfg_flatten is unconditional at fixed maximum, so every seed
    # exercises the fully protected output shape.
    for seed in (0, 2, 3):
        out = build_pipeline(_PAYLOAD, seed=seed, extra_options={})
        ast.parse(out)  # output must at least be valid Python
        compile_py_to_ir(out, strict=True)


def test_seeded_pipeline_output_compiles_strict_default_flags():
    out = build_pipeline(_PAYLOAD, seed=1, extra_options={})
    ast.parse(out)
    compile_py_to_ir(out, strict=True)


def test_strict_mode_accepts_toplevel_function_value_references():
    # LA-015 regression pin: top-level functions are bound module symbols in
    # Python -- strict mode must not reject valid programs that reference
    # them as values, whether aliased at module level or read inside another
    # function body (forward references included).  Genuinely unbound names
    # must still fail.
    import ast
    from irgen.compile import IrCompiler, UnresolvedNameError
    import pytest

    IrCompiler(strict=True).compile(ast.parse("def f():\n    return 1\ng = f\n"))
    IrCompiler(strict=True).compile(ast.parse(
        "def g():\n    h = f\n    return 1\ndef f():\n    return 2\n"))
    with pytest.raises(UnresolvedNameError):
        IrCompiler(strict=True).compile(ast.parse(
            "def f():\n    return 1\ng = never_defined\n"))
