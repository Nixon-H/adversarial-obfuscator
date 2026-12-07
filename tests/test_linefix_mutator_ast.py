"""LA-737 regression pins: AST-based mutation, never raw text edits."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.proof_soundness.mutator import ProofMutationEngine

STRING_TRAP = "def f(x):\n    s = \"a+b <= c 123\"\n    return x + 1\n"


def test_la737_strings_never_mutated():
    e = ProofMutationEngine(seed=3)
    for meth in (e._mutate_swap_add_sub, e._mutate_flip_comparison, e._mutate_change_literal):
        mut = meth(STRING_TRAP)
        ast.parse(mut)
        assert "a+b <= c 123" in mut, meth.__name__ + " corrupted string literal"


def test_la737_output_always_parseable():
    e = ProofMutationEngine(seed=5)
    src = "def f(x):\n    if x < 3:\n        return x + 1\n    return 0\n"
    for meth in (e._mutate_swap_add_sub, e._mutate_flip_comparison,
                 e._mutate_change_literal, e._mutate_remove_statement):
        ast.parse(meth(src))


def test_la737_no_fire_no_false_mutation():
    e = ProofMutationEngine(seed=3)
    # no comparison operators outside strings -> flip must not fire
    mut = e._mutate_flip_comparison(STRING_TRAP)
    assert mut == STRING_TRAP


def test_la737_no_raw_text_replace_in_strategies():
    src = open("scripts/proof_soundness/mutator.py").read()
    for meth in ("_mutate_swap_add_sub", "_mutate_flip_comparison", "_mutate_change_literal"):
        region = src.split("def " + meth)[1].split("\n    def ")[0]
        # scan only live code lines -- comments/docstrings describe the
        # pre-fix pattern in prose legitimately
        code_lines = [l for l in region.splitlines()
                      if l.strip() and not l.strip().startswith("#")
                      and not l.strip().startswith('"""') and "pre-fix" not in l]
        code = "\n".join(code_lines)
        assert "result = source.replace" not in code, meth + " still uses raw text replacement"


def test_la737_digit_scan_removed():
    src = open("scripts/proof_soundness/mutator.py").read()
    region = src.split("def _mutate_change_literal")[1].split("\n    def ")[0]
    assert "ch.isdigit()" not in region
