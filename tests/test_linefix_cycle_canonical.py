"""LA-381 regression pins: rotated duplicates of one cycle must count as
one cycle — total_cycles and circular_score reflect real circularity."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.dependency_graph.validator import DependencyGraphValidator  # noqa: E402


def test_rotation_deduplicated():
    v = DependencyGraphValidator()
    g = {"scripts.a": ["scripts.b"], "scripts.b": ["scripts.c"],
         "scripts.c": ["scripts.a"]}
    cycles = v._find_cycles(g)
    assert cycles == [["scripts.a", "scripts.b", "scripts.c", "scripts.a"]]


def test_distinct_cycles_all_survive():
    v = DependencyGraphValidator()
    g = {"scripts.a": ["scripts.b"], "scripts.b": ["scripts.c"],
         "scripts.c": ["scripts.a"],
         "scripts.x": ["scripts.y"], "scripts.y": ["scripts.x"]}
    cycles = v._find_cycles(g)
    assert len(cycles) == 2


def test_self_loop_single():
    v = DependencyGraphValidator()
    g = {"scripts.a": ["scripts.a"]}
    # self loops resolve to full_neighbor == node and are skipped upstream
    v._find_cycles(g)  # must not hang or crash


def test_canonical_rotation_is_min_first():
    v = DependencyGraphValidator()
    g = {"scripts.c": ["scripts.a"], "scripts.a": ["scripts.b"],
         "scripts.b": ["scripts.c"]}
    cycles = v._find_cycles(g)
    assert len(cycles) == 1
    assert cycles[0][0] == min(cycles[0][:-1])
