"""LA-451/452 regression pins: real bytecode comparison, full-depth CFG extraction."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.diversity.metrics import compute_bytecode_similarity, compute_cfg_similarity


def _write(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content)
    return str(p)


def test_la451_identical_sources_similarity_one(tmp_path):
    a = _write(tmp_path, "a.py", "x = 1\nprint(x)\n")
    b = _write(tmp_path, "b.py", "x = 1\nprint(x)\n")
    assert compute_bytecode_similarity(a, b) == 1.0


def test_la451_comment_only_difference_invisible(tmp_path):
    # bytecode, not source text: comments compile away
    a = _write(tmp_path, "a.py", "x = 1\nprint(x)\n")
    d = _write(tmp_path, "d.py", "x = 1\nprint(x)\n# padding comment\n")
    assert compute_bytecode_similarity(a, d) == 1.0


def test_la451_different_programs_lower(tmp_path):
    a = _write(tmp_path, "a.py", "x = 1\nprint(x)\n")
    c = _write(tmp_path, "c.py", "def f():\n  for i in range(9):\n    yield i\n")
    assert compute_bytecode_similarity(a, c) < 0.99


def test_la452_nested_control_flow_visible():
    t1 = ast.parse("def f():\n  if x:\n    for i in y:\n      while z:\n        pass\n")
    t2 = ast.parse("def f():\n  pass\n")
    assert compute_cfg_similarity(t1, t2) < 0.9


def test_la452_module_level_control_flow_counts():
    t3 = ast.parse("if x:\n  pass\n")
    t4 = ast.parse("pass\n")
    assert compute_cfg_similarity(t3, t4) < 1.0


def test_la452_positive_control_identical_trees():
    t5 = ast.parse("def f():\n  if x:\n    return 1\n")
    t6 = ast.parse("def f():\n  if x:\n    return 1\n")
    assert compute_cfg_similarity(t5, t6) == 1.0
