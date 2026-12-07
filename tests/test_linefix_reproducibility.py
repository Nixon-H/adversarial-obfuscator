"""LA-814/816/817 regression pins: AST-verified nondeterminism, anchored git, resilient inventory."""
import sys

sys.path.insert(0, ".")
from scripts.reproducibility.checker import _compute_check_score
from scripts.reproducibility.environment import _get_git_info, _get_installed_packages


def test_la814_comment_mentions_no_penalty(tmp_path):
    p = tmp_path / "a.py"
    p.write_text("# uses random generation and timestamp\nx = 1\n")
    score, _ = _compute_check_score(str(p), None, {})
    assert score == 100.0


def test_la814_real_random_penalized(tmp_path):
    p = tmp_path / "b.py"
    p.write_text("import random\nx = random.randint(1, 10)\n")
    score, notes = _compute_check_score(str(p), None, {})
    assert score == 60.0
    assert any("AST-verified" in n for n in notes)


def test_la814_binary_not_substring_guessed(tmp_path):
    p = tmp_path / "c.bin"
    p.write_bytes(b"\x7fELF random secrets time" + bytes(100))
    score, notes = _compute_check_score(str(p), None, {})
    assert score == 100.0
    assert any("not applicable" in n for n in notes)


def test_la814_real_time_penalized(tmp_path):
    p = tmp_path / "d.py"
    p.write_text("import time\nx = time.time()\n")
    score, _ = _compute_check_score(str(p), None, {})
    assert score == 80.0


def test_la816_git_anchored_at_repo():
    commit, dirty = _get_git_info()
    assert commit is not None and len(commit) == 40
    assert isinstance(dirty, bool)


def test_la817_inventory_resilient():
    pkgs = _get_installed_packages()
    assert len(pkgs) > 10
    assert "_inventory_note" not in pkgs

def test_la822_walk_sorted():
    src = open("scripts/reproducibility/scorer.py").read()
    assert "dirs.sort()" in src
    assert "sorted(files)" in src


def test_la823_unreadable_no_crash():
    from scripts.reproducibility.scorer import _hash_file
    assert len(_hash_file("/nonexistent/artifact_xyz")) == 64
