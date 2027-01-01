"""Regression tests for the controlled CPython allocator-residue evidence."""
import hashlib
import json
import struct
from pathlib import Path

from scripts.analyze_cpython_allocator_residue import (
    KEY_LEN,
    _header_shape,
    classify_hit,
)


def test_header_shape_distinguishes_live_and_zero_refcount_bytes_objects():
    pos = 96
    base = pos - 32
    data = bytearray(b"n" * 160)
    data[base:base + 32] = struct.pack("<QQQQ", 1, 0xA06D20, KEY_LEN, (1 << 64) - 1)
    live = _header_shape(bytes(data), pos, 0xA06D20)
    assert live["refcount_positive_plausible"] is True
    assert live["refcount_zero"] is False
    assert live["type_matches_probe_bytes_type"] is True
    assert classify_hit(
        header=live, matches_recorded_payload=True, object_kind="bytes"
    ) == "recorded_live_bytes_object_shape"

    data[base:base + 8] = struct.pack("<Q", 0)
    freed = _header_shape(bytes(data), pos, 0xA06D20)
    assert freed["refcount_zero"] is True
    assert classify_hit(
        header=freed, matches_recorded_payload=True, object_kind="bytes"
    ) == "recorded_freed_bytes_residue_shape"


def test_bytearray_recorded_hit_is_not_misclassified_as_inline_bytes():
    header = {"header_available": True, "type_matches_probe_bytes_type": False}
    assert classify_hit(
        header=header, matches_recorded_payload=True, object_kind="bytearray"
    ) == "recorded_bytearray_buffer_payload"


def test_committed_allocator_residue_evidence_is_consistent_and_redacted():
    report = json.loads((
        Path(__file__).resolve().parents[1] /
        "docs/evidence/crypto_profile_v2/cpython_allocator_residue.json"
    ).read_text())
    assert report["schema"] == "cpython-allocator-residue-scan/v1"
    rendered = json.dumps(report)
    assert "/home/" not in rendered
    assert "absmax-tmp" not in rendered
    assert "0x7f" not in rendered
    assert bytes((i * 31 + 17) % 256 for i in range(32)).hex() not in rendered
    assert report["probe_script"] == "cpython_allocator_residue_probe.py"
    probe_hash = hashlib.sha256((
        Path(__file__).resolve().parents[1] /
        "scripts/cpython_allocator_residue_probe.py"
    ).read_bytes()).hexdigest()
    assert report["probe_script_sha256"] == probe_hash
    analyzer_hash = hashlib.sha256((
        Path(__file__).resolve().parents[1] /
        "scripts/analyze_cpython_allocator_residue.py"
    ).read_bytes()).hexdigest()
    markdown = (
        Path(__file__).resolve().parents[1] /
        "docs/evidence/crypto_profile_v2/CPYTHON_ALLOCATOR_RESIDUE.md"
    ).read_text(encoding="utf-8")
    assert probe_hash in markdown
    assert analyzer_hash in markdown
    assert report["method"]["absolute_addresses_published"] is False
    assert report["method"]["key_bytes_published"] is False
    aggregate = report["aggregate"]
    assert aggregate["capture_count"] == 24
    assert aggregate["bytes_scanned"] == 491356160
    assert aggregate["members_scanned"] == 1334
    assert aggregate["exact_key_hits"] == 12
    assert aggregate["hits_at_recorded_payload"] == 12
    assert aggregate["hits_elsewhere"] == 0
    assert all(report["control_assessment"].values())

    phases = aggregate["phases"]
    for phase in ("never_allocated", "freed_bytes_reused",
                  "wiped_live_bytearray", "wiped_freed_bytearray"):
        assert phases[phase]["capture_count"] == 3
        assert phases[phase]["exact_key_hit_counts"] == [0, 0, 0]
    for phase in ("live_bytes", "live_bytearray",
                  "freed_bytes_minimal", "freed_bytes_gc"):
        assert phases[phase]["capture_count"] == 3
        assert phases[phase]["exact_key_hit_counts"] == [1, 1, 1]
        assert phases[phase]["hits_at_recorded_payload_counts"] == [1, 1, 1]
    assert phases["freed_bytes_minimal"]["classification_totals"] == {
        "recorded_freed_bytes_residue_shape": 3
    }
    assert phases["freed_bytes_gc"]["classification_totals"] == {
        "recorded_freed_bytes_residue_shape": 3
    }
    assert phases["live_bytes"]["classification_totals"] == {
        "recorded_live_bytes_object_shape": 3
    }
    assert report["method"]["operator_paths_redacted_to_basenames"] is True
    assert report["method"]["artifact_hash_paths_relative_to_capture_dir"] is True
    for capture in report["captures"]:
        assert set(capture["artifact_hashes"]) == {
            "memory/core.p0.gz", "memory/core_index.json", "scratch/probe_state.json"
        }
        for relname, rec in capture["artifact_hashes"].items():
            assert not relname.startswith("/")
            assert len(rec["sha256"]) == 64
            assert rec["size"] > 0
