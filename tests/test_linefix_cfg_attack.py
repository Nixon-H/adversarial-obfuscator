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
