"""LA-859/860 regression pins: erasure-scope honesty, hard-link detection."""
import os
import sys

sys.path.insert(0, ".")
from scripts.secure_cleanup import secure_cleanup_tree


def test_la859_erasure_scope_declared(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("data" * 100)
    res = secure_cleanup_tree(str(tmp_path), passes=1)
    assert res["erasure_scope"].startswith("filesystem_api_overwrite")


def test_la859_docstring_honest():
    src = open("scripts/secure_cleanup.py").read()
    assert "CANNOT guarantee" in src or "not_physical_erasure" in src


def test_la860_hardlinks_detected(tmp_path):
    target = tmp_path / "real.txt"
    target.write_text("secret" * 100)
    os.link(str(target), str(tmp_path / "alias.txt"))
    res = secure_cleanup_tree(str(tmp_path), passes=1)
    assert len(res["hardlinked_files"]) >= 1


def test_la860_no_hardlinks_empty(tmp_path):
    f = tmp_path / "solo.txt"
    f.write_text("x" * 50)
    res = secure_cleanup_tree(str(tmp_path), passes=1)
    assert res["hardlinked_files"] == []
