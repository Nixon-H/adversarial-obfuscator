"""LA-647 regression pins: knowledge entries are stable and non-duplicating.

Pre-fix every scan appended KB-0001-style sequence IDs, so repeated builds
both duplicated rows and made the same underlying knowledge impossible to
deduplicate across runs.  Entry identity is now derived from source-natural
keys and scans update in place; build() remains a fresh snapshot.
"""

import json
import subprocess

from scripts.knowledge_base.database import SecurityKnowledgeBase


def _write_multi_source_fixture(root):
    assumptions = root / "scripts" / "assumptions"
    tests = root / "tests"
    build = root / "build"
    assumptions.mkdir(parents=True)
    tests.mkdir()
    build.mkdir()
    (assumptions / "registry.py").write_text(
        'Assumption("TEE", "Linux", "OS", required=True)\n', encoding="utf-8"
    )
    (tests / "test_failures.py").write_text(
        "import pytest\n\ndef test_invalid_input_rejected():\n"
        "    with pytest.raises(ValueError):\n        raise ValueError('x')\n",
        encoding="utf-8",
    )
    (root / "attack_report.md").write_text(
        "## F167: Reality Score\nx\n## F168: Evidence Ledger\ny\n", encoding="utf-8"
    )
    (build / "proof_coverage_report.json").write_text(
        json.dumps({"passed": True, "coverage_pct": 100.0}), encoding="utf-8"
    )
    (build / "regression_report.md").write_text("✅ PASS one\n", encoding="utf-8")


def test_repeated_build_is_fresh_idempotent_and_stable(tmp_path):
    _write_multi_source_fixture(tmp_path)
    kb = SecurityKnowledgeBase(str(tmp_path))
    kb.build()
    first_ids = [e.entry_id for e in kb.entries]
    first_count = len(kb.entries)
    assert first_count == 6
    assert len(set(first_ids)) == first_count
    assert all(not e.entry_id.startswith(("KB-00", "KB-01")) for e in kb.entries)

    kb.build()
    assert len(kb.entries) == first_count
    assert [e.entry_id for e in kb.entries] == first_ids

    # Individual scans are also idempotent against the existing snapshot.
    kb.scan_assumptions()
    kb.scan_failures()
    kb.scan_attack_discoveries()
    assert len(kb.entries) == first_count
    assert [e.entry_id for e in kb.entries] == first_ids


def test_rescan_same_source_updates_existing_entry_not_duplicate(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    target = tests / "test_failures.py"
    target.write_text(
        "import pytest\n\ndef test_invalid_input_rejected():\n"
        "    with pytest.raises(ValueError):\n        raise ValueError('x')\n",
        encoding="utf-8",
    )
    kb = SecurityKnowledgeBase(str(tmp_path))
    kb.scan_failures()
    assert len(kb.entries) == 1
    original_id = kb.entries[0].entry_id
    assert original_id.startswith("KB-FAIL-")
    assert "1 exception-assertion blocks" in kb.entries[0].description

    target.write_text(target.read_text(encoding="utf-8") + "\n" + target.read_text(encoding="utf-8"), encoding="utf-8")
    kb.scan_failures()
    assert len(kb.entries) == 1
    assert kb.entries[0].entry_id == original_id
    assert "2 exception-assertion blocks" in kb.entries[0].description


def test_stable_ids_do_not_depend_on_scan_order(tmp_path):
    _write_multi_source_fixture(tmp_path)
    forward = SecurityKnowledgeBase(str(tmp_path))
    forward.scan_assumptions()
    forward.scan_failures()
    reverse = SecurityKnowledgeBase(str(tmp_path))
    reverse.scan_failures()
    reverse.scan_assumptions()

    forward_by_category = {e.category: e.entry_id for e in forward.entries}
    reverse_by_category = {e.category: e.entry_id for e in reverse.entries}
    assert forward_by_category == reverse_by_category


def test_fresh_build_drops_entries_whose_source_disappeared(tmp_path):
    assumptions = tmp_path / "scripts" / "assumptions"
    assumptions.mkdir(parents=True)
    source = assumptions / "registry.py"
    source.write_text('Assumption("X", "y", "z", required=True)\n', encoding="utf-8")
    kb = SecurityKnowledgeBase(str(tmp_path))
    kb.build()
    assert len(kb.entries) == 1

    source.unlink()
    kb.build()
    assert kb.entries == []


def test_fix_entry_identity_uses_commit_not_scan_sequence(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "kb@example.invalid"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "KB"], cwd=repo, check=True, capture_output=True)
    (repo / "x.py").write_text("X = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "x.py"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "fix incorrect x"], cwd=repo, check=True, capture_output=True)

    kb = SecurityKnowledgeBase(str(repo))
    kb.scan_fixes()
    kb.scan_fixes()
    assert len(kb.entries) == 1
    entry = kb.entries[0]
    assert entry.entry_id.startswith("KB-FIX-")
    assert entry.entry_id != "KB-0001"

    independent = SecurityKnowledgeBase(str(repo))
    independent.scan_fixes()
    assert independent.entries[0].entry_id == entry.entry_id
