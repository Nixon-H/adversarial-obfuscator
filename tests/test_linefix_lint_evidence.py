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


def test_file_at_returns_empty_for_added_file(tmp_path):
    """LA followup: a commit that ADDS a file must not crash the audit.

    The fail-closed ``_git`` wrapper raises on any nonzero exit, which made
    the ``if not old_src or not new_src`` skip-guard dead code: analysing a
    commit that adds a file crashed at ``git show base:newfile`` before the
    guard could skip it.  ``_file_at`` now maps exactly the legitimate
    not-in-rev git messages to "" while every other failure stays fatal.
    """
    import check_commit_removals as ccr
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "a.py").write_text("x = 1\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, check=True)
    (repo / "b.py").write_text("y = 2\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "adds b"], cwd=repo, check=True)
    import os
    cwd = os.getcwd()
    os.chdir(repo)
    try:
        # b.py does not exist at HEAD~1 -- must return "", not raise
        assert ccr._file_at("HEAD~1", "b.py") == ""
        # and it does exist at HEAD
        assert ccr._file_at("HEAD", "b.py") == "y = 2\n"
        # the full analysis over the adding commit must complete
        ccr.audit("HEAD~1", "HEAD")
    finally:
        os.chdir(cwd)


def test_file_at_still_fails_closed_on_bad_revision(tmp_path):
    """Negative control: a corrupt/bad revision is evidence corruption and
    must stay fatal -- only legitimate not-in-rev absences map to ""."""
    import check_commit_removals as ccr
    import subprocess, os
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    cwd = os.getcwd()
    os.chdir(repo)
    try:
        try:
            ccr._file_at("deadbeefdeadbeef", "x.py")
            raise AssertionError("bad revision must raise, not return empty")
        except ccr.GitEvidenceError:
            pass
    finally:
        os.chdir(cwd)
