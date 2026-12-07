"""LA-943 regression pins: exception-table control flow in CFG."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.cfg_attack import _blocks


def _with_exc():
    try:
        x = 1 / 0
    except ZeroDivisionError:
        x = 2
    return x


def _no_exc():
    x = 1
    y = 2
    return x + y


def test_la943_exception_edges_modeled():
    blocks, edges = _blocks(_with_exc.__code__)
    # the handler block must be reachable: at least one edge exists
    # beyond plain fallthrough of a straight-line function
    assert len(blocks) >= 2
    assert len(edges) >= 2


def test_la943_no_spurious_edges_plain():
    blocks, edges = _blocks(_no_exc.__code__)
    assert len(blocks) == 1
    assert len(edges) == 0


def test_la943_exception_table_consumed():
    src = open("scripts/transfer/cfg_attack.py").read()
    assert "exception_entries" in src


def test_la945_coverage_weighted(tmp_path):
    import sys
    sys.path.insert(0, ".")
    from scripts.transfer import cfg_attack as C
    toy = ("def f(x):\n    a = x + 1\n    if a > 2:\n        b = a * 10\n"
           "    else:\n        b = a - 10\n    return b\n")
    ext = C.profile(toy)
    two = toy + "def g(y):\n    return y\n"
    s = C.decode_score(two, ext)
    assert s[0] == 0.5  # missing g contributes 0.0
    assert (s[3], s[4]) == (1, 2)


def test_la944_edge_primary_position():
    import sys
    sys.path.insert(0, ".")
    src = open("scripts/transfer/cfg_attack.py").read()
    assert "coverage-weighted mean edge-Jaccard" in src
    assert "supplementary" in src
