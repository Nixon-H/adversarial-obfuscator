"""Regression pins for obfuscator/adversarial.py line-audit fixes."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_la185_docstring_future_import_stays_valid():
    """Constants must not land before `from __future__` — the count loop
    used to break on the docstring and insert at index 1, producing
    invalid Python."""
    from obfuscator.adversarial import _inject_prompt_constants
    tree = ast.parse('"""doc"""\nfrom __future__ import annotations\nimport os\nx = 1\n')
    _inject_prompt_constants(tree, ["injected"], 0)
    out = ast.unparse(tree)
    compile(out, "<t>", "exec")  # raises SyntaxError if invalid
    # the constant must come after the future import
    assert out.index("annotations") < out.index("_nx_prompt_0")


def test_la185_future_only_module_stays_valid():
    from obfuscator.adversarial import _inject_prompt_constants
    tree = ast.parse("from __future__ import annotations\nx = 1\n")
    _inject_prompt_constants(tree, ["injected"], 0)
    compile(ast.unparse(tree), "<t>", "exec")


def test_la185_docstring_keeps_position():
    """The module docstring must remain body[0] — it is not a docstring
    otherwise."""
    from obfuscator.adversarial import _inject_prompt_constants
    tree = ast.parse('"""doc"""\nx = 1\n')
    _inject_prompt_constants(tree, ["injected"], 0)
    assert isinstance(tree.body[0], ast.Expr)
    assert tree.body[0].value.value == "doc"


def test_la191_cmp_dispatch_is_lazy():
    """LA-191 verified already-remediated; pin the invariant: comparison
    dispatch must be an if/elif chain — a result dict eagerly evaluates
    every operator, raising on type-incompatible pairs the program never
    invoked."""
    src = open("obfuscator/vm_dispatch.py").read()
    idx = src.index("_h_cmp")
    body = src[idx:idx + 1500]
    assert "elif" in body, "comparison dispatch must be lazy elif-chain"
    # the eager-dict shape: a dict literal containing multiple comparisons
    import re
    assert not re.search(r"\{[^}]*_a==_b[^}]*_a<_b[^}]*\}", body), \
        "eager comparison dict detected"
