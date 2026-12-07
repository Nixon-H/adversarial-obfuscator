"""LA-706 regression pins: slice input/output use-def analysis."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.payload.dispersal import PayloadDisperser


def _analyze(src):
    tree = ast.parse(src)
    fn = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)][0]
    return PayloadDisperser()._dataflow_vars(fn.body)


def test_la706_middle_statement_inputs_captured():
    inp, _ = _analyze("def f(a):\n    x = a + 1\n    z = x + y\n    return z\n")
    assert "y" in inp  # read in middle stmt, never written -> input


def test_la706_write_before_read_not_input():
    inp, out = _analyze("def g():\n    w = 5\n    q = w + 1\n    return q\n")
    assert "w" not in inp
    assert "w" in out


def test_la706_loop_targets_not_inputs():
    inp, _ = _analyze("def h():\n    for i in range(5):\n        print(i)\n")
    assert "i" not in inp


def test_la706_use_def_separate_roles():
    inp, out = _analyze("def f(a):\n    x = a + 1\n    return x\n")
    assert "a" in inp      # external state read before any write
    assert "x" in out      # written within the slice
    assert "a" not in out  # never written here
