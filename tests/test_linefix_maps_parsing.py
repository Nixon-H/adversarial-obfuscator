"""LA-071 regression pin: /proc/self/maps parsing must not glue the inode
number onto the pathname."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_parser_uses_whitespace_split():
    src = open(os.path.join(REPO, "runtime", "src", "integrity.rs")).read()
    assert "split_whitespace" in src
    # the active code line is gone (the explanatory comment may mention it)
    assert "line.splitn(5" not in src


def test_path_field_index_correct():
    """maps rows: address perms offset dev inode pathname — the pathname
    is the sixth whitespace-separated field, with variable padding."""
    src = open(os.path.join(REPO, "runtime", "src", "integrity.rs")).read()
    assert "cols[5..]" in src


def test_simulated_parse():
    """Simulate the fixed parse against a real-format maps line."""
    line = "00400000-00452000 r-xp 00000000 08:02 173521     /usr/bin/cat"
    cols = line.split()
    assert len(cols) >= 6
    assert cols[1] == "r-xp"
    path = " ".join(cols[5:])
    assert path == "/usr/bin/cat", f"parse defect: got {path!r}"
    # the pre-fix logic demonstrates the defect it caused:
    broken = line.split(' ', 4)
    assert broken[4].strip() != "/usr/bin/cat"  # inode glued on
