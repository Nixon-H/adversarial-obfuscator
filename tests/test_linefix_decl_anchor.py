"""LA-340 regression pins: C passes must use the shared depth-0
declaration anchor, not the naive newline-static search."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CT = os.path.join(os.path.dirname(__file__), "..", "scripts",
                  "c_transform.py")


def test_no_naive_anchor_remains():
    src = open(CT).read()
    assert 'source.find("\nstatic ")' not in src
    assert 'new_source.find("\nstatic ")' not in src


def test_all_three_sites_delegate():
    src = open(CT).read()
    # junk injection, subset-sum, MBA slots all use the helper
    assert src.count("_declaration_anchor(source)") >= 2
    assert "_declaration_anchor(new_source)" in src


def test_no_silent_noop():
    import ast as _ast
    src = open(CT).read()
    # strip docstrings/comments: the helper documentation quotes the
    # anti-pattern it replaced -- scan live code only
    tree = _ast.parse(src)
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.Module)) and node.body:
            first = node.body[0]
            if isinstance(first, _ast.Expr) and isinstance(first.value, _ast.Constant):
                first.value.value = ""
    live = _ast.unparse(tree)
    assert "first_static" not in live


def test_anchor_semantics_behavioral():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    import scripts.c_transform as ct
    # byte-zero static found
    assert ct._declaration_anchor("static int d = 0;\nint main(){return 0;}\n") == 0
    # struct body avoided
    src = ("template <class T> struct S {\n    static const bool v = true;\n};\n"
           "#include <stdio.h>\nstatic int x = 1;\n")
    at = ct._declaration_anchor(src)
    assert not src[at:at+40].startswith("    static")  # not the in-struct one
