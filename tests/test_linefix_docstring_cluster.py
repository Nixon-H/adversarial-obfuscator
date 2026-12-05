"""LA-167/169/181 regression pins: docstrings survive speculation injection,
honey-function insertion, and all three adaptive injection paths."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_speculation_preserves_function_docstring():
    from obfuscator.speculation_obfuscation import obfuscate_with_speculation
    src = 'def documented(x):\n    """spec docs"""\n    return x + 1\n'
    ns = {}
    exec(obfuscate_with_speculation(src), ns)
    survivors = [v.__doc__ for k, v in ns.items()
                 if callable(v) and getattr(v, "__doc__", None) and "spec docs" in v.__doc__]
    assert survivors, "speculation injection destroyed the docstring"


def test_honey_preserves_module_docstring():
    from obfuscator.llm_resilient import HoneyFunctionInjector
    src = '"""module docs"""\n\nx = 1\n'
    out = HoneyFunctionInjector(count=2, seed=42).inject(ast.parse(src))
    ns = {}
    exec(ast.unparse(out), ns)
    assert ns.get("__doc__") == "module docs"


def test_honey_preserves_with_imports():
    from obfuscator.llm_resilient import HoneyFunctionInjector
    src = '"""module docs"""\nimport os\nx = 1\n'
    out = HoneyFunctionInjector(count=2, seed=42).inject(ast.parse(src))
    ns = {}
    exec(ast.unparse(out), ns)
    assert ns.get("__doc__") == "module docs"


def test_adaptive_opaque_preserves_docstring():
    import obfuscator.adaptive_rewriter as ar
    src = 'def documented(x):\n    """opaque docs"""\n    y = x + 1\n    return y * 2\n'
    inst = ar.AdaptiveRewriter()
    tree = inst._inject_opaque_predicates(ast.parse(src))
    ast.fix_missing_locations(tree)
    ns = {}
    exec(ast.unparse(tree), ns)
    docs = [v.__doc__ for v in ns.values() if callable(v) and getattr(v, "__doc__", None)]
    assert any("opaque docs" in str(d) for d in docs), f"docs: {docs}"


def test_adaptive_junk_preserves_docstring():
    import obfuscator.adaptive_rewriter as ar
    src = 'def documented(x):\n    """junk docs"""\n    y = x + 1\n    return y * 2\n'
    inst = ar.AdaptiveRewriter()
    tree = inst._inject_mimicking_junk(ast.parse(src))
    ast.fix_missing_locations(tree)
    ns = {}
    exec(ast.unparse(tree), ns)
    docs = [v.__doc__ for v in ns.values() if callable(v) and getattr(v, "__doc__", None)]
    assert any("junk docs" in str(d) for d in docs), f"docs: {docs}"


def test_helper_shared():
    import obfuscator.adaptive_rewriter as ar
    assert hasattr(ar, "_leading_docstring_index")
    assert ar._leading_docstring_index([]) == 0
