"""LA-930 regression pins: best-match opcode-table pairing."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.extended import vm_distance


def _mk(tables):
    return "\n".join(
        "def f%d():\n    while _pc:\n        if _op:\n            pass\n        elif _op:\n            pass\n    _code = %s" % (i, tuple((n, 0) for n in t))
        for i, t in enumerate(tables))


def test_la930_swapped_order_zero_distance(tmp_path):
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text(_mk([(1, 2, 3), (10, 20, 30)]))
    b.write_text(_mk([(10, 20, 30), (1, 2, 3)]))
    assert vm_distance(str(a), str(b)) == 0.0


def test_la930_real_difference_detected(tmp_path):
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text(_mk([(1, 2, 3), (10, 20, 30)]))
    b.write_text(_mk([(1, 2, 3), (10, 99, 30)]))
    d = vm_distance(str(a), str(b))
    assert d is not None and d > 0


def test_la930_basis_declared():
    src = open("scripts/transfer/extended.py").read()
    assert "greedy_minimum_distance" in src
    assert "structural_heuristic" in src
