"""LA-671 regression pins: shared atomic write contract for rewrite tools."""
import os
import sys
import tempfile

sys.path.insert(0, "scripts/lint")
import _atomic_write as aw


def test_la671_refuses_unparseable():
    fh = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    fh.write("x = 1\n")
    fh.close()
    try:
        assert aw.atomic_write_python(fh.name, "def broken(:\n") is False
        assert open(fh.name).read() == "x = 1\n", "refused write must not touch file"
    finally:
        os.unlink(fh.name)


def test_la671_atomic_valid_write():
    fh = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    fh.write("x = 1\n")
    fh.close()
    try:
        assert aw.atomic_write_python(fh.name, "x = 2\n") is True
        assert open(fh.name).read() == "x = 2\n"
        assert not os.path.exists(fh.name + ".atomic-rewrite.tmp"), "temp must be renamed away"
    finally:
        os.unlink(fh.name)


def test_la671_no_raw_writes_in_tools():
    for f in ("scripts/lint/clean_unused_locals.py",
              "scripts/lint/remove_pure_dead_statements.py",
              "scripts/lint/repair_removed_imports.py",
              "scripts/lint/repair_removed_statements.py"):
        src = open(f).read()
        assert 'open(path, "w", encoding="utf-8").write(new_src)' not in src, f
        assert "_atomic_write" in src, f


def test_la671_helper_is_shared():
    assert os.path.exists("scripts/lint/_atomic_write.py")
