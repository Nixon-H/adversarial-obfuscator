"""LA-664/667 regression pins: lint audit evidence integrity."""
import ast
import sys

sys.path.insert(0, "scripts/lint")
import check_commit_removals as ccr


def test_la664_fstring_plain_string_key_match():
    t1 = ast.parse('print(f"hello")')
    t2 = ast.parse('print("hello")')
    s1 = ccr._statements(t1)
    s2 = ccr._statements(t2)
    assert s1 and s2
    assert s1[0][0] == s2[0][0], "f-string and plain-string forms must key identically"


def test_la664_git_failure_fails_closed():
    try:
        ccr._git("show", "nonexistent-revision-xyz:file.py")
        raise AssertionError("failed git must raise")
    except ccr.GitEvidenceError:
        pass


def test_la664_normalise_folds_fstrings():
    n1 = ccr._normalise('x = f"abc"')
    n2 = ccr._normalise('x = "abc"')
    assert n1 is not None and n1 == n2


def test_la667_ruff_rc_honored():
    src = open("scripts/lint/clean_unused_imports.py").read()
    assert "proc.returncode not in (0, 1)" in src
    assert "FileNotFoundError" in src


def test_la667_atomic_validated_write():
    src = open("scripts/lint/clean_unused_imports.py").read()
    assert "os.replace" in src, "writes must be atomic"
    assert "ast.parse(new_src)" in src, "rewrite must be parse-validated"
    assert 'open(path, "w", encoding="utf-8").write(new_src)' not in src
