"""LA-319 regression pins: attack-surface enumeration must not
double-count open() or scan generated/evidence artifacts."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ENUM = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "attack_surface", "enumerator.py")


def test_open_not_duplicated():
    src = open(ENUM).read()
    assert '"open(", "open("' not in src


def test_directory_pruning():
    src = open(ENUM).read()
    assert "_PRUNE" in src
    assert '"fixtures"' in src
    assert '"builds"' in src


def test_size_cap():
    src = open(ENUM).read()
    assert "200_000" in src


def test_pruned_trees_excluded_behavioral():
    from scripts.attack_surface.enumerator import AttackSurfaceEnumerator
    root = os.path.join(os.path.dirname(__file__), "..")
    e = AttackSurfaceEnumerator(os.path.abspath(root))
    files = e._find_py_files()
    for f in files:
        comps = f.split("/")
        assert "fixtures" not in comps
        assert "build" not in comps
        assert "builds" not in comps
    assert len(files) > 100  # real source still enumerated
