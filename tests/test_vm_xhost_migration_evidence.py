"""Regression tests for the bounded cross-host migration nonce evidence."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_PATH = ROOT / "docs/evidence/ai_assurance/vm_xhost_migration_nonce_summary.json"
REPORT_PATH = ROOT / "docs/evidence/ai_assurance/vm_xhost_migration_nonce.md"


def _load_summary():
    return json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))


def test_xhost_summary_is_bounded_ai_assisted_and_redacted():
    report = _load_summary()
    assert report["schema"] == "vm-xhost-migration-nonce/v1"
    assert "AI-assisted" in report["classification"]
    assert "not independent human review" in report["classification"]
    rendered = json.dumps(report)
    assert "/home/" not in rendered
    assert "absmax-tmp" not in rendered
    env = report["environment"]
    assert env["acceleration"].startswith("KVM")
    assert env["ram_mib"] == 128
    assert env["initramfs_sha256"] == "a23bbf04cef02b89819655f289eb67191bd56979bc1a76a878242b9efe27afe6"
    # Source and restore are distinct Devin cloud sandbox sessions.
    assert env["source_host_session"] != env["restore_host_trial_a_session"]
    assert env["source_host_session"] != env["restore_host_trial_b_session"]
    assert env["restore_host_trial_a_session"] != env["restore_host_trial_b_session"]


def test_xhost_trial_a_records_cross_host_nonce_reuse():
    report = _load_summary()
    trial = report["trials"]["A_plain_no_vmgenid"]
    assert trial["cross_host_nonce_reuse_observed"] is True
    assert trial["identical_seq_nonce_pairs"] == 5
    assert trial["overlapping_sequence_positions"] == 6
    assert trial["source_emissions"] == 19
    assert trial["restore_emissions"] == 9
    # The five identical pairs are consecutive sequences 13-17.
    seqs = [pair["seq"] for pair in trial["identical_pairs_detail"]]
    assert seqs == [13, 14, 15, 16, 17]
    # Every identical pair is a full 32-byte lowercase hex value.
    for pair in trial["identical_pairs_detail"]:
        assert len(pair["nonce"]) == 64
        int(pair["nonce"], 16)
    # Migration state integrity record is present.
    assert len(trial["migration_file_gz_sha256"]) == 64
    assert trial["migration_file_bytes"] == 32456392
    assert len(trial["serial_source_sha256"]) == 64
    assert len(trial["serial_restore_sha256"]) == 64
    assert report["interpretation"]["cross_host_execution_fork_reuses_randomness"] is True


def test_xhost_trial_b_pending_state_is_honestly_marked():
    report = _load_summary()
    trial = report["trials"]["B_vmgenid_fresh_auto_guid"]
    # Trial B is executed but its analysis is blocked by cloud quota; the
    # record must not present it as completed or as negative evidence.
    assert trial["analysis_status"] == "pending"
    assert "out_of_quota" in trial["restore_serial_fetch"]
    assert "completed" in trial["restore_execution"]
    assert len(trial["migration_file_gz_sha256"]) == 64
    assert len(trial["serial_source_sha256"]) == 64


def test_xhost_report_is_consistent_with_summary():
    report_text = REPORT_PATH.read_text(encoding="utf-8")
    normalized = " ".join(report_text.split())
    assert "AI-assisted" in report_text
    assert "not independent human review" in report_text
    assert "five consecutive byte-identical" in normalized
    assert "sequences 13" in normalized
    assert "out_of_quota" in report_text
    assert "pending" in normalized
    assert "PARTIALLY_RESOLVED" in report_text
    assert "/home/" not in report_text
    assert "absmax-tmp" not in report_text
    # The trial-A identical values in the report match the summary JSON.
    summary = _load_summary()
    for pair in summary["trials"]["A_plain_no_vmgenid"]["identical_pairs_detail"]:
        assert pair["nonce"] in report_text
