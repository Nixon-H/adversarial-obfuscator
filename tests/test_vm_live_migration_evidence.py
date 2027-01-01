"""Regression tests for the bounded same-host live-migration nonce evidence."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_PATH = ROOT / "docs/evidence/ai_assurance/vm_live_migration_nonce_summary.json"
REPORT_PATH = ROOT / "docs/evidence/ai_assurance/vm_live_migration_nonce.md"


def _load_summary():
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))


def _walk_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _walk_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_keys(item)


def test_live_migration_summary_is_bounded_ai_assisted_and_redacted():
    report = _load_summary()
    assert report["schema"] == "vm-live-network-migration-nonce-summary/v1"
    assert report["ai_assisted"] is True
    assert report["not_independent_human_review"] is True
    assert report["scope"]["cross_host"] is False
    assert report["scope"]["same_host_loopback_tcp_live_migration"] is True
    assert report["scope"]["live_network_migration"] is True
    assert report["scope"]["concurrent_migration_destination"] is True
    rendered = json.dumps(report)
    assert "/home/" not in rendered
    assert "absmax-tmp" not in rendered
    keys = set(_walk_keys(report))
    assert "forked_source_random_values" not in keys
    assert "random_value_overlap_between_forked_source_and_destination" not in keys
    assert "same host only" in report["limitations"][0]
    assert report["protocol"]["controlled_fork_is_not_normal_live_migration"] is True
    hash_count = sum(
        len(trial["hashes"])
        for trials in report["conditions"].values()
        for trial in trials
    )
    assert hash_count == 72


def test_live_migration_trials_and_aggregates_are_internally_consistent():
    report = _load_summary()
    expected_conditions = {"vmgenid_absent", "vmgenid_fixed_same_guid", "vmgenid_auto"}
    assert set(report["conditions"]) == expected_conditions
    assert set(report["aggregate"]) == expected_conditions
    for condition in expected_conditions:
        trials = report["conditions"][condition]
        aggregate = report["aggregate"][condition]
        assert len(trials) == 3
        assert aggregate["trial_count"] == 3
        fork_counts = [
            t["controlled_fork_phase"]["random_value_overlap_count"]
            for t in trials
        ]
        identical_sequences = [
            t["controlled_fork_phase"]["shared_sequences_with_identical_random_values"]
            for t in trials
        ]
        assert aggregate["controlled_fork_overlap_counts"] == fork_counts
        assert aggregate["controlled_fork_identical_sequence_values"] == identical_sequences
        assert aggregate["controlled_fork_trials_with_any_random_value_overlap"] == sum(
            bool(count) for count in fork_counts
        )
        assert all(t["standard_phase"]["random_value_overlap_count"] == 0 for t in trials)
        assert all(t["standard_phase"]["shared_sequence_count"] == 0 for t in trials)
        assert aggregate["standard_trials_with_any_random_value_overlap"] == 0
        assert all(t["controlled_fork_phase"]["forked_source_random_value_count"] == 9 for t in trials)
        assert all(t["controlled_fork_phase"]["shared_sequence_count"] == 9 for t in trials)
        elapsed = [t["migration_elapsed_s"] for t in trials]
        assert aggregate["migration_elapsed_s_range"] == [min(elapsed), max(elapsed)]
        for trial in trials:
            assert trial["migration_elapsed_s"] > 0
            assert trial["migration_total_time_ms"] > 0
            assert trial["migration_transferred_bytes"] > 0
            assert trial["hashes"]["probe.c"]["sha256"] == report["scope"]["probe_sha256"]
            assert trial["hashes"]["initramfs.cpio.gz"]["sha256"] == report["scope"]["initramfs_sha256"]
            for rec in trial["hashes"].values():
                assert re.fullmatch(r"[0-9a-f]{64}", rec["sha256"])
                assert rec["size"] > 0


def test_live_migration_guid_control_outcomes_are_exactly_the_reported_boundary():
    report = _load_summary()
    absent = report["aggregate"]["vmgenid_absent"]
    fixed = report["aggregate"]["vmgenid_fixed_same_guid"]
    auto = report["aggregate"]["vmgenid_auto"]
    assert absent["controlled_fork_overlap_counts"] == [4, 3, 4]
    assert absent["controlled_fork_identical_sequence_values"] == [
        [9, 10, 11, 12], [9, 10, 11], [9, 10, 11, 12]
    ]
    assert fixed["controlled_fork_overlap_counts"] == [3, 4, 4]
    assert fixed["controlled_fork_identical_sequence_values"] == [
        [9, 10, 11], [9, 10, 11, 12], [9, 10, 11, 12]
    ]
    assert auto["controlled_fork_overlap_counts"] == [0, 0, 0]
    assert auto["controlled_fork_identical_sequence_values"] == [[], [], []]
    assert auto["destination_guid_changed_from_source_before_count"] == 3
    assert absent["destination_guid_changed_from_source_before_count"] == 0
    assert fixed["destination_guid_changed_from_source_before_count"] == 0

    for trial in report["conditions"]["vmgenid_fixed_same_guid"]:
        ids = trial["vm_generation_id"]
        source_guid = ids["source_before_migration"]["guid"]
        assert source_guid
        assert ids["destination_before_migration"]["guid"] == source_guid
        assert ids["destination_after_controlled_fork"]["guid"] == source_guid
        assert ids["destination_changed_from_source_before"] is False
    for trial in report["conditions"]["vmgenid_auto"]:
        ids = trial["vm_generation_id"]
        source_guid = ids["source_before_migration"]["guid"]
        destination_guid = ids["destination_before_migration"]["guid"]
        assert source_guid and destination_guid
        assert source_guid != destination_guid
        assert ids["destination_after_controlled_fork"]["guid"] == destination_guid
        assert ids["destination_changed_from_source_before"] is True


def test_live_migration_markdown_preserves_the_interpretation_boundary():
    text = REPORT_PATH.read_text(encoding="utf-8")
    assert "AI-assisted operational evidence, not independent\nhuman review" in text
    assert "not** clone-safety evidence" in text
    assert "real, concurrently running QEMU process" in text
    assert "same host" in text.lower()
    assert "not cross-host" in text.lower() or "not\n  test cross-host" in text.lower()
    assert "fixed-GUID condition is the causal control" in text
    assert "do not show that QEMU re-randomizes a GUID" in text
    assert "B14 remains **PARTIALLY_RESOLVED**" in text
    assert "independent human reproduction" in text
