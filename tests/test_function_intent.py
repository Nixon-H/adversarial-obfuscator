"""Tests for Function Intent Obfuscation (Item 78)."""
import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obfuscator.function_intent import FunctionIntentObfuscator


SAMPLE_CODE = """
def encrypt(data, key):
    result = data ^ key
    return result
"""

MULTI_FUNC = """
def validate(input_data):
    return input_data > 0

def parse(data):
    return data.split(",")
"""


def test_misleading_names():
    obf = FunctionIntentObfuscator(seed=42)
    tree = ast.parse(SAMPLE_CODE)
    tree = obf.obfuscate_intent(tree)
    func = tree.body[0]
    assert isinstance(func, ast.FunctionDef)
    orig_keywords = ["encrypt", "compress", "serialize", "encode", "pack", "obfuscate"]
    found_misleading = any(kw in func.name for kw in orig_keywords)
    assert found_misleading, f"Name '{func.name}' not in expected misleading set"
    assert func.name != "encrypt", f"Name should not be 'encrypt', got '{func.name}'"


def test_signature_swapped():
    obf = FunctionIntentObfuscator(seed=42)
    src = """
def _mix(first, second):
    return first * 10 + second

out = _mix(1, 2)
"""
    original = ast.parse(src).body[0]
    original_params = [arg.arg for arg in original.args.args]
    tree = obf.obfuscate_intent(ast.parse(src))
    func = tree.body[0]
    swapped_params = [arg.arg for arg in func.args.args]
    assert swapped_params != original_params
    ns = {}
    exec(compile(ast.unparse(tree), "<test>", "exec"), ns)
    assert ns["out"] == 12


def test_fake_docstrings():
    obf = FunctionIntentObfuscator(seed=42)
    tree = ast.parse(SAMPLE_CODE)
    tree = obf.obfuscate_intent(tree)
    func = tree.body[0]
    assert isinstance(func, ast.FunctionDef)
    first_stmt = func.body[0]
    has_docstring = (
        isinstance(first_stmt, ast.Expr)
        and isinstance(first_stmt.value, ast.Constant)
        and isinstance(first_stmt.value.value, str)
        and len(first_stmt.value.value) > 10
    )
    assert has_docstring, "Expected a fake docstring as first statement"


def test_preserves_semantics():
    obf = FunctionIntentObfuscator(seed=42)
    src = """
def compute_double(x):
    return x * 2
"""
    tree = ast.parse(src)
    tree = obf.obfuscate_intent(tree)
    code = ast.unparse(tree)
    compile(code, "<test>", "exec")
    exec_globals = {}
    exec(code, exec_globals)
    func_name = tree.body[0].name
    assert exec_globals[func_name](5) == 10


def test_multiple_functions():
    obf = FunctionIntentObfuscator(seed=42)
    tree = ast.parse(MULTI_FUNC)
    tree = obf.obfuscate_intent(tree)
    code = ast.unparse(tree)
    compile(code, "<test>", "exec")
    exec_globals = {}
    exec(code, exec_globals)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert node.name != "validate", "Name should be changed"
            assert node.name != "parse", "Name should be changed"


def test_obfuscate_intent_returns_ast():
    obf = FunctionIntentObfuscator(seed=42)
    tree = ast.parse(SAMPLE_CODE)
    result = obf.obfuscate_intent(tree)
    assert isinstance(result, ast.AST)
    assert isinstance(result, ast.Module)


def test_name_map_updated():
    obf = FunctionIntentObfuscator(seed=42)
    tree = ast.parse(SAMPLE_CODE)
    obf.obfuscate_intent(tree)
    name_map = obf.get_name_map()
    assert "encrypt" in name_map
    assert name_map["encrypt"] != "encrypt"


def test_semantics_beyond_positional_single_calls():
    """LA-1324: the positional-only probes missed exactly the cases a
    parameter/intent rewrite is most likely to break. Each case executes
    the transformed module and compares against untransformed semantics.
    """
    cases = [
        # keyword calls -- the transform must not corrupt binding when
        # callers use parameter names
        ("def mix(first, second): return first * 10 + second\n"
         "r = mix(first=1, second=2)\n", "r", 12),
        # keyword call in reverse written order
        ("def mix(first, second): return first * 10 + second\n"
         "r = mix(second=2, first=1)\n", "r", 12),
        # default parameters partially overridden by keyword
        ("def scle(v, factor=3): return v * factor\n"
         "r = scle(4)\ns = scle(4, factor=5)\n", ("r", "s"), (12, 20)),
        # recursion -- self-calls must stay coherent after renaming/swap
        ("def fact(n): return 1 if n <= 1 else n * fact(n - 1)\n"
         "r = fact(5)\n", "r", 120),
        # closure capturing the outer binding
        ("def outer(x):\n"
         "    def inner(y): return x + y\n"
         "    return inner\n"
         "r = outer(10)(5)\n", "r", 15),
        # multiple call sites, mixed positional and keyword
        ("def add2(a, b): return a + b\n"
         "p = add2(1, 2)\nq = add2(a=10, b=20)\n", ("p", "q"), (3, 30)),
    ]
    for src, probe, expected in cases:
        obf = FunctionIntentObfuscator(seed=42)
        tree = obf.obfuscate_intent(ast.parse(src))
        code = ast.unparse(tree)
        ref_ns, obf_ns = {}, {}
        exec(compile(src, "<ref>", "exec"), ref_ns)
        exec(compile(code, "<obf>", "exec"), obf_ns)
        probes = probe if isinstance(probe, tuple) else (probe,)
        expects = expected if isinstance(expected, tuple) else (expected,)
        for pr, exp in zip(probes, expects):
            assert ref_ns[pr] == exp, "reference fixture wrong: %s" % pr
            assert obf_ns[pr] == exp, (
                "transformed semantics diverge for %s: got %r, want %r\n"
                "transformed code:\n%s" % (pr, obf_ns[pr], exp, code))


def test_valid_python_output():
    examples = [
        ("def add(a, b): return a + b", (2, 3), 5),
        ("def check(value): return value is True", (False,), False),
        ("def keygen(): return 42", (), 42),
        ("def decode(msg): return msg.lower()", ("HI",), "hi"),
    ]
    for src, args, expected in examples:
        obf = FunctionIntentObfuscator(seed=42)
        tree = obf.obfuscate_intent(ast.parse(src))
        code = ast.unparse(tree)
        ns = {}
        exec(compile(code, "<test>", "exec"), ns)
        func_name = tree.body[0].name
        assert ns[func_name](*args) == expected
