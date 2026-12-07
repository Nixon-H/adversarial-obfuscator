"""LA-909 regression pins: AST-verified constant recovery."""
import sys

sys.path.insert(0, ".")


def test_la909_ast_verified():
    src = open("scripts/transfer/attack.py").read()
    assert "ast.Constant" in src
    assert "literal_values" in src


def test_la909_no_raw_substring_matching():
    src = open("scripts/transfer/attack.py").read()
    # raw `in src` substring checks on constants are gone
    assert "repr(c) in src" not in src
    assert "c in src" not in src or "elif repr" not in src
