"""Regression tests for the extended VM snapshot/migration nonce evidence."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_PATH = ROOT / "docs/evidence/ai_assurance/vm_snapshot_nonce_extended_summary.json"
REPORT_PATH = ROOT / "docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md"


def _load_summary():
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))


def test_extended_vm_summary_is_bounded_ai_assisted_and_redacted():
    report = _load_summary()
    assert report["schema"] == "vm-snapshot-nonce-extended-summary/v1"
    assert report["ai_assisted_not_human_independent"] is True
    rendered = json.dumps(report)
    assert "/home/" not in rendered
    assert "absmax-tmp" not in rendered
    not_tested = report["bounded_conclusion"]["not_tested"]
    assert "cross-host restore" in not_tested
    assert "KVM" in not_tested
    assert any("live migration" in item for item in not_tested)
    assert report["environment"]["acceleration"] == "TCG; /dev/kvm absent"
    hash_count = sum(
        len(trial["hashes"])
        for group in (
            report["external_memory_state_migration_file_trials"],
            report["vmgenid_memory_state_migration_file_trials"],
            report["internal_qcow2_snapshot_trials"],
        )
        for trial in group
    )
    assert hash_count == 108


def test_unmitigated_external_trials_replay_restore_and_multi_draw_reuse():
    report = _load_summary()
    trials = report["external_memory_state_migration_file_trials"]
    assert len(trials) == 5
    assert report["bounded_conclusion"]["external_trials_total"] == 5
    assert report["bounded_conclusion"]["external_trials_with_multi_draw_reuse"] == 5
    for trial in trials:
        assert trial["restore_proven_by_sequence_replay"] is True
        assert trial["nonce_reuse_observed"] is True
        identical = trial["shared_sequences_with_identical_random_values"]
        assert len(identical) in {3, 4}
        assert identical[:1] == [9]
        assert len(identical) >= 2  # multi-draw, not a single serial-line artifact
        assert set(identical) <= set(trial["shared_sequence_numbers"])
        assert "migration-state.bin" in trial["hashes"]
        assert trial["hashes"]["migration-state.bin"]["size"] > 100_000_000
        for rec in trial["hashes"].values():
            assert re.fullmatch(r"[0-9a-f]{64}", rec["sha256"])
            assert rec["size"] > 0


def test_vmgenid_trials_show_zero_reuse_with_logged_fresh_restore_guids():
    report = _load_summary()
    trials = report["vmgenid_memory_state_migration_file_trials"]
    conclusion = report["bounded_conclusion"]
    assert len(trials) == 4
    assert conclusion["vmgenid_trials_total"] == 4
    assert conclusion["vmgenid_trials_with_reuse"] == 0
    assert conclusion["vmgenid_guid_logged_trials"] == 3
    assert conclusion["vmgenid_guid_logged_restore_differs"] == 3
    logged = [trial for trial in trials if trial["guid_logged"]]
    assert len(logged) == 3
    for trial in trials:
        assert trial["vmgenid_enabled"] is True
        assert trial["restore_proven_by_sequence_replay"] is True
        assert trial["nonce_reuse_observed"] is False
        assert trial["shared_sequences_with_identical_random_values"] == []
        assert trial["shared_sequence_numbers"] == list(range(9, 19))
    for trial in logged:
        ids = trial["vm_generation_id"]
        before = ids["primary_before_migration"]["guid"]
        after = ids["primary_after_migration"]["guid"]
        restore = ids["restore"]["guid"]
        assert before == after
        assert restore != before
        assert ids["restore_differs_from_primary_before"] is True


def test_internal_snapshot_repeats_are_not_cited_as_safety_evidence():
    report = _load_summary()
    trials = report["internal_qcow2_snapshot_trials"]
    assert len(trials) == 3
    for trial in trials:
        assert trial["nonce_emissions"] == 23
        assert trial["repeated_sequence_numbers"] == [11, 12, 13, 14, 15, 16]
        assert trial["identical_repeated_sequence_numbers"] == [11]
        assert "not" in trial["interpretation_note"] or "only" in trial["interpretation_note"]
    text = REPORT_PATH.read_text(encoding="utf-8")
    normalized = " ".join(text.split())
    assert "did **not** generalize" in normalized
    assert "must not be cited as a safety result" in normalized
    assert "not a universal guarantee" in normalized
    assert "no independent human operator has reproduced it" in normalized
    assert "B14 remains **PARTIALLY_RESOLVED**" in normalized
