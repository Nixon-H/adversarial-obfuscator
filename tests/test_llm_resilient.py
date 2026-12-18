"""Tests for LLM-resilient AST obfuscation passes."""
import ast
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obfuscator.llm_resilient import ContextCollapseObfuscator, HoneyFunctionInjector


SIMPLE_FUNC = """
def greet(name):
    msg = "hello " + name
    return msg
"""


def test_context_collapse_produces_valid_python():
    tree = ast.parse(SIMPLE_FUNC)
    obf = ContextCollapseObfuscator(depth=5, dead_vars=10, seed=123)
    result = obf.obfuscate(tree)
    code = ast.unparse(result)
    compile(code, "<test>", "exec")
    assert isinstance(result, ast.Module)
    ns = {}
    exec(code, ns)
    assert ns["greet"]("world") == "hello world"


def test_context_collapse_has_deep_nesting():
    tree = ast.parse(SIMPLE_FUNC)
    depth = 10
    obf = ContextCollapseObfuscator(depth=depth, dead_vars=10, seed=123)
    result = obf.obfuscate(tree)
    func_def = next(
        stmt for stmt in result.body if isinstance(stmt, ast.FunctionDef))

    outer_if = next(stmt for stmt in func_def.body if isinstance(stmt, ast.If))

    def nested_if_depth(stmt):
        depth_seen = 0
        node = stmt
        while isinstance(node, ast.If):
            depth_seen += 1
            assert len(node.body) == 1
            node = node.body[0]
        return depth_seen

    # Ten wrappers from _build_nested_if, plus four guard checks inside the
    # wrapped try body.  The old count was only a lower bound and did not
    # measure nesting at all.
    assert nested_if_depth(outer_if) == depth
    if_count = sum(isinstance(child, ast.If) for child in ast.walk(func_def))
    assert if_count == depth + 4


def test_context_collapse_string_encoding():
    tree = ast.parse('x = "secret_message"')
    obf = ContextCollapseObfuscator(depth=2, dead_vars=5, seed=123)
    result = obf.obfuscate(tree)
    code = ast.unparse(result)
    assert "b64decode" in code, "Expected base64.b64decode call"
    assert "c2VjcmV0X21lc3NhZ2U=" in code
    assert "secret_message" not in code, "String should be base64 encoded"
    ns = {}
    exec(code, ns)
    assert ns["x"] == "secret_message"


def test_context_collapse_execution_preserves_semantics():
    src = """
def greet(name):
    msg = "hello " + name
    return msg
print(greet("world"))
"""
    tree = ast.parse(src)
    obf = ContextCollapseObfuscator(depth=4, dead_vars=5, seed=123)
    tree = obf.obfuscate(tree)
    code = ast.unparse(tree)
    ns = {}
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        exec(code, ns)
    assert stdout.getvalue() == "hello world\n"
    assert ns["greet"]("world") == "hello world"


def test_context_collapse_dead_vars_present():
    tree = ast.parse(SIMPLE_FUNC)
    dead_vars = 20
    obf = ContextCollapseObfuscator(depth=3, dead_vars=dead_vars, seed=123)
    result = obf.obfuscate(tree)
    code = ast.unparse(result)
    # Each dead variable is assigned once; all but the last are read once by
    # the next chain step.  With seed 123 the first link is pinned exactly.
    assert code.count("_nx_dc_") == 2 * dead_vars - 1
    assert "_nx_dc_0_7672 = 1144839923" in code


def test_context_collapse_guard_vars_present():
    tree = ast.parse(SIMPLE_FUNC)
    obf = ContextCollapseObfuscator(depth=3, dead_vars=5, seed=123)
    result = obf.obfuscate(tree)
    code = ast.unparse(result)
    # Fixed-seed pin: this sample is exact, rather than a circular check
    # against the same production pool being tested.
    expected = [
        "_nx_gc_enabled",
        "_nx_hw_bound",
        "_nx_crypto_init",
        "_nx_integrity_ok",
    ]
    assert obf._guard_vars == expected
    for guard in expected:
        assert f"{guard} = True" in code
        assert f"if not {guard}:" in code


def test_context_collapse_does_not_instrument_vm_b_runtime_handlers():
    """VM-B interpreter handlers are compiler-runtime machinery, not payload
    logic; collapsing each one was the small-fixture artifact blowup."""
    from obfuscator.vm_dispatch import virtualize_source

    source = "def f(x):\n    if x:\n        return x + 1\n    return 0\n"
    vm_source, stats = virtualize_source(source, seed=12345, family="b")
    assert stats["virtualized"] == 1
    tree = ast.parse(vm_source)
    result = ContextCollapseObfuscator(depth=15, dead_vars=50, seed=123).obfuscate(tree)
    handlers = [n for n in ast.walk(result)
                if isinstance(n, ast.FunctionDef) and n.name.startswith("_h_")]
    assert handlers, "test requires the VM-B nested handler shape"
    for handler in handlers:
        assert not any(
            isinstance(n, ast.Name) and n.id.startswith(("_nx_dc_", "_nx_gc_"))
            for n in ast.walk(handler)
        ), "context-collapse noise leaked into VM runtime handler " + handler.name


def test_honey_function_injector_adds_functions():
    tree = ast.parse(SIMPLE_FUNC)
    injector = HoneyFunctionInjector(count=3, seed=123)
    result = injector.inject(tree)
    func_names = [stmt.name for stmt in result.body if isinstance(stmt, ast.FunctionDef)]
    honey_funcs = [n for n in func_names if "_nx_honey_" in n]
    assert len(honey_funcs) == 3
    assert len(set(honey_funcs)) == 3
    assert "greet" in func_names


def test_honey_functions_are_valid_python():
    tree = ast.parse(SIMPLE_FUNC)
    injector = HoneyFunctionInjector(count=5, seed=123)
    result = injector.inject(tree)
    code = ast.unparse(result)
    ns = {}
    exec(code, ns)
    assert ns["greet"]("world") == "hello world"
    assert sum(name.startswith("_nx_honey_") for name in ns) == 5


def test_honey_functions_contain_real_algorithms():
    tree = ast.parse(SIMPLE_FUNC)
    injector = HoneyFunctionInjector(count=5, seed=123)
    result = injector.inject(tree)
    code = ast.unparse(result)
    ns = {}
    exec(code, ns)
    honey = {name: fn for name, fn in ns.items() if name.startswith("_nx_honey_")}
    assert {name.split("_")[3] for name in honey} == {
        "xor", "crc32", "json", "aes", "base64",
    }

    by_algo = {}
    for name, fn in honey.items():
        for algo in ("xor_block", "crc32", "json_parse", "aes_key_schedule", "base64_decode"):
            if f"_nx_honey_{algo}_" in name:
                by_algo[algo] = fn
    assert by_algo["xor_block"](b"abc", b"\x01") == b"`cb"
    assert by_algo["crc32"](b"123456789") == 0xCBF43926
    assert by_algo["base64_decode"]("aGVsbG8=") == b"hello"
    schedule = by_algo["aes_key_schedule"](bytes(16))
    assert len(schedule) == 44
    assert schedule[:5] == [
        [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0],
        [0x62, 0x63, 0x63, 0x63],
    ]


def test_honey_json_parse_template_is_a_real_json_parser():
    tree = ast.parse(SIMPLE_FUNC)
    injector = HoneyFunctionInjector(count=5, seed=123)
    ns = {}
    exec(ast.unparse(injector.inject(tree)), ns)
    json_fn = next(fn for name, fn in ns.items()
                   if name.startswith("_nx_honey_json_parse_"))
    assert json_fn('{"a":"b"}') == {"a": "b"}


def test_both_passes_compose():
    tree = ast.parse(SIMPLE_FUNC)
    obf = ContextCollapseObfuscator(depth=5, dead_vars=10, seed=123)
    tree = obf.obfuscate(tree)
    injector = HoneyFunctionInjector(count=3, seed=123)
    tree = injector.inject(tree)
    code = ast.unparse(tree)
    ns = {}
    exec(code, ns)
    assert isinstance(tree, ast.Module)
    assert ns["greet"]("world") == "hello world"
    assert sum(name.startswith("_nx_honey_") for name in ns) == 3


def test_multiple_functions_all_obfuscated():
    source = """
def foo():
    return "alpha"

def bar():
    return "beta"
"""
    tree = ast.parse(source)
    obf = ContextCollapseObfuscator(depth=4, dead_vars=5, seed=123)
    result = obf.obfuscate(tree)
    func_defs = [s for s in result.body if isinstance(s, ast.FunctionDef)]
    assert len(func_defs) == 2
    code = ast.unparse(result)
    assert "alpha" not in code, "String 'alpha' should be encoded"
    assert "beta" not in code, "String 'beta' should be encoded"
    ns = {}
    exec(code, ns)
    assert ns["foo"]() == "alpha"
    assert ns["bar"]() == "beta"
