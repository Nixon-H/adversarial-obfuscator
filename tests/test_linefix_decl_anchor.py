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
    src = open(CT).read()
    # the junk injection silent-noop shape is gone
    assert "if first_static < 0:" not in src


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
