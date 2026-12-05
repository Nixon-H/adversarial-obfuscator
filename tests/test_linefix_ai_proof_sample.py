"""LA-475: the flagship AI-proof sample was not valid Python.

SAMPLE_B raised SyntaxError at its first expression, and even after
syntax repair the dynamic type construction and _sys.write call were
invalid runtime operations -- the advertised hardened sample could not
compile or execute.  Rewritten with the same protection layers as
valid, executable Python.
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _body():
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "ai_proof.py"), encoding="utf-8").read()
    return re.search(r'SAMPLE_B = r"""(.*?)"""', src, re.S).group(1)


def test_sample_b_compiles():
    compile(_body(), "<sample_b>", "exec")  # raises on invalid Python


def test_sample_b_executes_and_prints():
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        exec(compile(_body(), "<sample_b>", "exec"), {})
    finally:
        sys.stdout = old
    assert "test" in buf.getvalue(), \
        "the protected path must actually emit through the dispatch chain"


def test_protection_layers_present():
    body = _body()
    assert "opaque predicate" in body
    assert "_nX2" in body and "_nX10" in body, "layer functions missing"
    assert "getattr" in body, "dynamic dispatch layer missing"
    assert "exec(" not in body, "the sample must not use bare exec"
