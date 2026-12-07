"""LA-646 regression pins: fix mining preserves actionable per-commit evidence.

Pre-fix scan_fixes collapsed all matching commits into one aggregate count and
kept only a few `--oneline` strings.  These pins require individual structured
commit records with classification, exact feature/component linkage, changed
files, and statically verified regression-pin evidence.
"""

import os
import subprocess

from scripts.knowledge_base.database import SecurityKnowledgeBase


def _git(repo, *args):
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _init_repo(repo):
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "kb-test@example.invalid")
    _git(repo, "config", "user.name", "KB Test")


def _commit_file(repo, path, content, message):
    full = repo / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    _git(repo, "add", path)
    _git(repo, "commit", "-q", "-m", message)


def _scan(repo):
    kb = SecurityKnowledgeBase(str(repo))
    kb.scan_fixes()
    return [e for e in kb.entries if e.category == "fix"]


def test_each_fix_commit_is_actionable_structured_record(tmp_path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    first_message = (
        "fix LA-9001 incorrect opaque_predicates auth bypass\n\n"
        "Multi-line evidence body.\n"
        "Pins: tests/test_auth_pin.py"
    )
    _commit_file(repo, "scripts/auth_boundary.py", "BOUNDARY = True\n", first_message)
    # The pin lands in a follow-up commit; the original commit body still
    # names it, so current-tree linkage must be recovered across commits.
    _commit_file(
        repo,
        "tests/test_auth_pin.py",
        "# LA-9001 regression pin\n\ndef test_auth_pin():\n    assert True\n",
        "fix LA-9001 add regression pin",
    )
    _commit_file(
        repo,
        "scripts/state_machine.py",
        "STATE = 'fresh'\n",
        "fix LA-9002 stale duplicate state accumulation",
    )

    entries = _scan(repo)
    assert len(entries) == 3
    assert not any(e.title.startswith("Git history:") for e in entries)
    assert len({e.metadata["commit_hash"] for e in entries}) == 3

    by_subject = {e.metadata["subject"]: e for e in entries}
    boundary = by_subject["fix LA-9001 incorrect opaque_predicates auth bypass"]
    assert boundary.metadata["commit_hash"] == _git(repo, "rev-parse", "HEAD~2")
    assert boundary.metadata["body"] == "Multi-line evidence body.\nPins: tests/test_auth_pin.py"
    assert "security_vulnerability" in boundary.metadata["fix_kinds"]
    assert "correctness" in boundary.metadata["fix_kinds"]
    assert boundary.metadata["classification_basis"].startswith("transparent_keyword")
    assert boundary.metadata["audit_finding_ids"] == ["LA-9001"]
    assert "opaque_predicates" in boundary.metadata["registry_feature_ids"]
    assert boundary.metadata["affected_components"] == ["auth_boundary"]
    assert (
        boundary.metadata["regression_verification"]["overall"]
        == "pin_files_present_and_explicitly_linked_not_executed"
    )
    assert boundary.timestamp == _git(repo, "show", "-s", "--format=%aI", "HEAD~2")
    assert "commit_hash=" + boundary.metadata["commit_hash"] in boundary.evidence
    assert "changed_file=scripts/auth_boundary.py" in boundary.evidence

    pin_commit = by_subject["fix LA-9001 add regression pin"]
    pin_verification = pin_commit.metadata["regression_verification"]
    assert pin_verification["overall"] == "pin_files_present_and_explicitly_linked_not_executed"
    assert pin_verification["scope"].endswith("not_test_execution")
    assert pin_verification["pins"] == [{
        "path": "tests/test_auth_pin.py",
        "present": True,
        "explicitly_linked": True,
        "content_inspected": True,
        "status": "present_explicitly_linked_not_executed",
    }]

    state_commit = by_subject["fix LA-9002 stale duplicate state accumulation"]
    assert "state_lifecycle" in state_commit.metadata["fix_kinds"]
    assert state_commit.metadata["audit_finding_ids"] == ["LA-9002"]
    assert state_commit.metadata["file_count"] == 1


def test_missing_regression_pin_is_reported_not_assumed(tmp_path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    _commit_file(
        repo,
        "tests/test_disappearing_pin.py",
        "# LA-9010 pin\n",
        "fix LA-9010 malformed parser input",
    )
    _git(repo, "rm", "-q", "tests/test_disappearing_pin.py")
    _git(repo, "commit", "-q", "-m", "remove obsolete experiment")

    entries = _scan(repo)
    assert len(entries) == 1
    verification = entries[0].metadata["regression_verification"]
    assert verification["overall"] == "pin_file_missing"
    assert verification["pins"][0]["status"] == "missing_in_current_tree"


def test_git_worktree_file_gitdir_is_scanned(tmp_path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    _commit_file(repo, "scripts/example.py", "X = 1\n", "fix LA-9020 wrong example")
    worktree = tmp_path / "linked-worktree"
    _git(repo, "worktree", "add", "--detach", str(worktree), "HEAD")
    assert (worktree / ".git").is_file(), "fixture must exercise the worktree .git-file form"

    entries = _scan(worktree)
    assert len(entries) == 1
    assert entries[0].metadata["subject"] == "fix LA-9020 wrong example"


def test_no_aggregate_evidence_cap_or_execution_overclaim(tmp_path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    for index in range(12):
        _commit_file(
            repo,
            "scripts/module%02d.py" % index,
            "X = %d\n" % index,
            "fix LA-9100 incorrect batch item %d" % index,
        )
    # One commit touches many files to prove the evidence is not capped at ten.
    for index in range(12):
        path = "scripts/bulk%02d.py" % index
        (repo / path).write_text("X = 1\n", encoding="utf-8")
    _git(repo, "add", "scripts")
    _git(repo, "commit", "-q", "-m", "fix LA-9101 incorrect bulk handling")

    entries = _scan(repo)
    assert len(entries) == 13
    bulk = entries[0]
    assert bulk.metadata["file_count"] == 12
    assert len([x for x in bulk.evidence if x.startswith("changed_file=")]) == 12
    assert bulk.metadata["regression_verification"]["scope"].endswith("not_test_execution")
    assert "not_executed" in bulk.metadata["regression_verification"]["overall"]
    assert bulk.evidence_basis == "commit_record"
    assert os.path.basename(bulk.source) != "log"


def test_no_hidden_fifty_commit_cap_and_explicit_limit_is_honest(tmp_path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    for index in range(55):
        _commit_file(
            repo,
            "scripts/history.py",
            "X = %d\n" % index,
            "fix LA-9200 incorrect history item %d" % index,
        )

    entries = _scan(repo)
    assert len(entries) == 55, "the old implicit git log -50 window must not truncate history"
    assert all(e.metadata["scan_commit_limit"] is None for e in entries)

    limited_kb = SecurityKnowledgeBase(str(repo), fix_commit_limit=7)
    limited_kb.scan_fixes()
    assert len(limited_kb.entries) == 7
    assert all(e.metadata["scan_commit_limit"] == 7 for e in limited_kb.entries)


def test_invalid_fix_commit_limit_rejected(tmp_path):
    for invalid in (0, -1, True, 1.5, "10"):
        try:
            SecurityKnowledgeBase(str(tmp_path), fix_commit_limit=invalid)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError("invalid fix_commit_limit accepted: %r" % (invalid,))
