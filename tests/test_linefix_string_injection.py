"""LA-338: string decrypt injection hit the prototype, not the definition.

encrypt_strings used bare-name find() + first-later-brace: with a
forward declaration present, the decrypt call landed in an unrelated
function while the real __Pyx_InitStrings body never ran it -- payload
strings stayed encrypted or got multiply-XORed.  The anchor is now the
definition shape: name + parameter list + opening brace.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SHAPE = re.escape("__Pyx_InitStrings") + r"\s*\([^)]*\)\s*\{"


def test_source_uses_definition_shape():
    src = open(os.path.join(ROOT, "scripts", "c_transform.py"),
               encoding="utf-8").read()
    assert "re.escape(_CYX_STRING_TAB_INIT)" in src
    assert "new_source.find(_CYX_STRING_TAB_INIT)" not in src, \
        "bare-name find must never come back"


def test_definition_matched_prototype_not():
    src = ("static int __Pyx_InitStrings(void);\n"
           "static int other(void) {\n    return 1;\n}\n"
           "static int __Pyx_InitStrings(void) {\n    int x = 0;\n}\n")
    m = re.search(SHAPE, src)
    assert m is not None
    assert "static" in src[max(0, m.start() - 20):m.start()], \
        "the match must be the definition occurrence"


def test_prototype_only_and_callsite_unmatched():
    assert re.search(SHAPE, "static int __Pyx_InitStrings(void);\n") is None
    assert re.search(SHAPE, "int f(void) {\n    __Pyx_InitStrings();\n}\n") is None
