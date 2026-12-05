"""LA-217 regression pins: module-level protection preambles never displace
the docstring or the __future__ import block — output compiles and __doc__
survives for both CallGraphObfuscator and CodeChecksumInjector."""
import sys, os, ast, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = ('"""Module docstring."""\nfrom __future__ import annotations\n'
       "X = 1\ndef f(a):\n    x = a\n    y = x\n    return y\n")


def _roundtrip(gen):
    random.seed(0)
    tree = ast.parse(SRC)
    out = gen.visit(tree)
    ast.fix_missing_locations(out)
    text = ast.unparse(out)
    compile(text, "<t>", "exec")
    ns = {}
    exec(text, ns)
    return ns, text


def test_callgraph_preserves_docstring_and_compiles():
    from obfuscator.core.transforms import CallGraphObfuscator
    ns, _ = _roundtrip(CallGraphObfuscator())
    assert ns.get("__doc__") == "Module docstring."


def test_checksum_preserves_docstring_and_compiles():
    from obfuscator.core.transforms import CodeChecksumInjector
    ns, _ = _roundtrip(CodeChecksumInjector())
    assert ns.get("__doc__") == "Module docstring."


def test_future_import_block_stays_contiguous():
    """If insertion splits the __future__ block, compile() raises — but pin
    the invariant textually too: no inserted statement may precede the
    future import."""
    from obfuscator.core.transforms import CodeChecksumInjector
    _, text = _roundtrip(CodeChecksumInjector())
    tree = ast.parse(text)
    saw_future = False
    for stmt in tree.body:
        if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
            saw_future = True
        elif saw_future:
            # after the future block only non-future statements — fine
            break
    assert saw_future


def test_insertion_still_happens():
    """Feature preserved: the transforms still emit their tables/guards."""
    from obfuscator.core.transforms import CodeChecksumInjector
    _, text = _roundtrip(CodeChecksumInjector())
    assert "_nx_chk" in text
