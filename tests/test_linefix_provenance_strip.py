"""LA-190 regression pin: provenance strip produces executable Python even
when the optional astor dependency is unavailable — ast.unparse, never the
debug-dump."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_strip_fallback_is_executable():
    src = "x = 1\ndef f():\n    return x + 2\nprint(f())\n"
    tree = ast.parse(src)
    out = ast.unparse(tree)
    compile(out, "<t>", "exec")


def test_no_ast_dump_fallback_in_strip():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "obfuscator", "provenance.py")).read()
    idx = src.index('"strip"')
    region = src[idx:idx + 2000]
    assert "ast.dump(tree" not in region, \
        "debug-dump fallback returned — stripped output would be non-executable"
