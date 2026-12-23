"""Regression tests for the context-aware crypto-v2 memory scanner."""
import base64
import gzip
import io
import json
import random
import struct
import tarfile
from pathlib import Path

from scripts.analyze_crypto_v2_memory_context import (
    KeySpec,
    _secret_arg_value,
    build_extended_fragment_index,
    build_fragment_index,
    positive_control,
    scan_capture,
    scan_overlapping_fragments,
    scan_overlapping_fragments_reference,
    scan_region,
)


def _fragment_index(key: bytes):
    return build_fragment_index([KeySpec("test_key", key)])


def test_overlapping_fragment_scanner_finds_every_key_window():
    key = bytes(range(32))
    fragments = _fragment_index(key)
    hits = scan_overlapping_fragments(key, fragments)
    assert [pos for pos, _frag in hits] == list(range(25))
    assert hits == scan_overlapping_fragments_reference(key, fragments)


def test_overlapping_fragment_scanner_matches_reference_in_noise():
    key = bytes(range(32, 64))
    fragments = _fragment_index(key)
    prefix = bytes((i * 37 + 11) % 256 for i in range(8191))
    suffix = bytes((i * 19 + 7) % 256 for i in range(4093))
    data = prefix + key + suffix
    fast = sorted(scan_overlapping_fragments(data, fragments))
    ref = sorted(scan_overlapping_fragments_reference(data, fragments))
    assert fast == ref
    assert {pos for pos, _frag in fast} >= {len(prefix) + i for i in range(25)}


def test_overlapping_fragment_scanner_matches_reference_across_chunk_boundaries():
    key = bytes(range(64, 96))
    fragments = _fragment_index(key)
    noise = bytearray((i * 31 + 13) % 256 for i in range(8192))
    for pos in (0, 1, 1022, 1023, 1024, 1025, 2047, 2048, 4095, 4096):
        data = bytearray(noise)
        data[pos:pos + len(key)] = key
        fast = sorted(scan_overlapping_fragments(
            bytes(data), fragments, chunk_positions=1024))
        ref = sorted(scan_overlapping_fragments_reference(bytes(data), fragments))
        assert fast == ref
        assert {p for p, _frag in fast} >= {pos + i for i in range(25)}


def test_extended_fragment_scanner_matches_reference_on_deterministic_mixed_input():
    rng = random.Random(20261222)
    key = bytes(rng.randrange(256) for _ in range(32))
    data = bytearray(rng.randrange(256) for _ in range(4096))
    data[101:101 + len(key)] = key
    data[1500:1500 + 64] = key.hex().encode("ascii")
    data[3000:3000 + len(key)] = key[::-1]
    fragments = build_extended_fragment_index([KeySpec("test_key", key)])
    raw = bytes(data)
    fast = sorted(scan_overlapping_fragments(raw, fragments, chunk_positions=257))
    ref = sorted(scan_overlapping_fragments_reference(raw, fragments))
    assert fast == ref
    positions = {pos for pos, _frag in fast}
    assert {101 + i for i in range(25)} <= positions
    assert {3000 + i for i in range(25)} <= positions
    assert 1500 in positions


def test_positive_control_is_nonvacuous_and_distinguishes_base64_alphabets():
    key = bytes((i * 31 + 17) % 256 for i in range(32))
    assert base64.b64encode(key) != base64.urlsafe_b64encode(key)
    control = positive_control()
    assert control["pass"] is True
    assert control["observed_overlapping_positions"] == 25
    assert control["overlapping_positions_match_reference"] is True
    assert control["all_scanned_full_copy_transforms_detected"] is True
    assert control["missing_full_copy_transforms"] == []
    assert control["partial_only_fragment_detected"] is True
    assert control["partial_only_reversed_fragment_detected"] is True
    assert control["partial_only_encoded_fragment_detected"] is True
    assert control["partial_only_reversed_encoded_fragment_detected"] is True
    assert control["partial_only_independent_base64_fragment_detected"] is True
    assert control["partial_only_reversed_independent_base64_fragment_detected"] is True
    assert control["partial_only_independent_base64url_fragment_detected"] is True
    assert control["partial_only_reversed_independent_base64url_fragment_detected"] is True


def test_secret_arg_at_path_indirection_avoids_command_line_secret(tmp_path):
    secret_file = tmp_path / "factor.hex"
    secret_file.write_text("  abcdef0123456789\n", encoding="utf-8")
    assert _secret_arg_value("@" + str(secret_file)) == "abcdef0123456789"
    assert _secret_arg_value("abcdef0123456789") == "abcdef0123456789"


def test_overlapping_fragment_scanner_small_fallback_without_numpy(monkeypatch):
    import scripts.analyze_crypto_v2_memory_context as scanner

    key = bytes(range(32))
    fragments = _fragment_index(key)
    monkeypatch.setattr(scanner, "HAS_NUMPY", False)
    hits = scan_overlapping_fragments(b"noise" + key, fragments)
    assert [pos for pos, _frag in hits] == [5 + i for i in range(25)]


def test_region_scan_distinguishes_full_copy_from_partial_only_fragment():
    key = bytes(range(64, 96))
    spec = KeySpec("test_key", key)
    fragments = _fragment_index(key)
    region = {"start": 4096, "end": 8192, "perms": "rw-p", "path": ""}

    full_data = b"A" * 97 + key + b"Z" * 100
    full = scan_region(
        full_data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region=region, specs=[spec], fragment_index=fragments)
    assert len(full["exact_hits"]) == 1
    assert full["fragment_hits"]
    assert not any(not h["contained_in_full_raw_copy"] for h in full["fragment_hits"])

    partial_data = b"A" * 97 + key[9:17] + b"Z" * 100
    partial = scan_region(
        partial_data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region=region, specs=[spec], fragment_index=fragments)
    assert not partial["exact_hits"]
    assert len(partial["fragment_hits"]) == 1
    hit = partial["fragment_hits"][0]
    assert hit["key_offset"] == 9
    assert hit["orientation"] == "forward"
    assert hit["contained_in_full_raw_copy"] is False
    assert hit["mapping_class"] == "anonymous_rw"
    assert hit["allocation_context"]["offset_mod16"] == 97 % 16


def test_region_scan_finds_reversed_hex_and_base64_transformations():
    key = bytes(range(96, 128))
    spec = KeySpec("test_key", key)
    fragments = _fragment_index(key)
    data = (
        b"x" * 31 + key[::-1] +
        b"y" * 17 + key.hex().encode("ascii") +
        b"u" * 11 + key.hex().upper().encode("ascii") +
        b"z" * 13 + base64.b64encode(key) +
        b"q" * 7 + base64.urlsafe_b64encode(key)
    )
    scan = scan_region(
        data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    transforms = {h["transform"] for h in scan["transformed_hits"]}
    assert {"reversed_raw", "hex_lower", "hex_upper", "base64", "base64url"} <= transforms


def test_region_scan_finds_spaced_and_unicode_encoded_transformations():
    key = bytes(range(96, 128))
    spec = KeySpec("test_key", key)
    fragments = _fragment_index(key)
    hx = key.hex().encode("ascii")
    b64 = base64.b64encode(key).decode("ascii")
    data = (
        b"x" * 31 + b" ".join(hx[i:i + 2] for i in range(0, len(hx), 2)) +
        b"y" * 17 + b":".join(hx[i:i + 2] for i in range(0, len(hx), 2)) +
        b"u" * 11 + hx.decode("ascii").encode("utf-16le") +
        b"z" * 13 + b64.encode("utf-16le")
    )
    scan = scan_region(
        data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    transforms = {h["transform"] for h in scan["transformed_hits"]}
    assert {"hex_spaced", "hex_colon", "hex_utf16le", "base64_utf16le"} <= transforms
    assert not scan["exact_hits"]


def test_extended_fragment_scanner_detects_partial_hex_and_base64_copies():
    key = bytes(range(32, 64))
    spec = KeySpec("test_key", key)
    fragments = build_extended_fragment_index([spec])
    hex_part = key.hex().encode("ascii")[3:19]
    b64_part = base64.b64encode(key)[5:17]
    data = b"n" * 41 + hex_part + b"m" * 37 + b64_part + b"z" * 19
    scan = scan_region(
        data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    encoded = [h for h in scan["fragment_hits"] if h["kind"] == "encoded_fragment"]
    assert any(
        h["encoding"] == "hex_lower" and h["encoded_offset"] == 3
        and not h["contained_in_full_copy"] for h in encoded
    )
    assert any(
        h["encoding"] == "base64" and h["encoded_offset"] == 5
        and not h["contained_in_full_copy"] for h in encoded
    )
    assert all(h["fragment_width_bytes"] >= 12 for h in encoded)
    assert all(h["sequence_offset"] == 0 for h in encoded)


def test_encoded_fragments_inside_full_hex_copy_are_not_partial_only():
    key = bytes(range(64, 96))
    spec = KeySpec("test_key", key)
    fragments = build_extended_fragment_index([spec])
    data = b"n" * 41 + key.hex().encode("ascii") + b"z" * 19
    scan = scan_region(
        data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    encoded = [h for h in scan["fragment_hits"] if h["kind"] == "encoded_fragment"]
    assert encoded
    assert any(h["encoding"] == "hex_lower" for h in encoded)
    assert all(
        h["contained_in_full_copy"] for h in encoded
        if h["encoding"] == "hex_lower" and h["orientation"] == "forward"
    )


def test_extended_fragment_scanner_detects_independent_base64_raw_fragments():
    key = bytes(range(32, 64))
    spec = KeySpec("test_key", key)
    fragments = build_extended_fragment_index([spec])
    forward = base64.b64encode(key[9:17])
    reversed_part = base64.b64encode(key[::-1][9:17])
    data = b"n" * 41 + forward + b"m" * 37 + reversed_part + b"z" * 19
    scan = scan_region(
        data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    encoded = [h for h in scan["fragment_hits"] if h["kind"] == "encoded_fragment"]
    assert any(
        h["encoding"] == "base64" and h["encoded_basis"] == "independent_raw_fragment_encoding"
        and h["key_offset"] == 9 and h["orientation"] == "forward"
        and not h["contained_in_full_copy"] for h in encoded
    )
    assert any(
        h["encoding"] == "base64" and h["encoded_basis"] == "independent_raw_fragment_encoding"
        and h["key_offset"] == 9 and h["orientation"] == "reversed"
        and not h["contained_in_full_copy"] for h in encoded
    )
    url_data = b"u" * 23 + base64.urlsafe_b64encode(key[13:21]) + b"v" * 29
    url_scan = scan_region(
        url_data, process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(url_data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    url_encoded = [h for h in url_scan["fragment_hits"] if h["kind"] == "encoded_fragment"]
    assert any(
        h["encoding"] == "base64url" and h["encoded_basis"] == "independent_raw_fragment_encoding"
        and h["key_offset"] == 13 and h["orientation"] == "forward"
        and not h["contained_in_full_copy"] for h in url_encoded
    )
    assert all(h["sequence_offset"] == 0 for h in encoded)


def test_bytes_inline_payload_shape_detection_positive_control():
    key = bytes(range(96, 128))
    spec = KeySpec("test_key", key)
    fragments = _fragment_index(key)
    payload_start = 96
    base = payload_start - 32
    data = bytearray(b"n" * 192)
    data[base:base + 24] = struct.pack("<QQQ", 1, id(bytes), len(key))
    data[payload_start:payload_start + len(key)] = key
    scan = scan_region(
        bytes(data), process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    shapes = scan["exact_hits"][0]["allocation_context"]["inside_cpython_object_payload_shape"]
    assert any(item["object_type"] == "bytes" for item in shapes)


def test_bytearray_header_is_not_misclassified_as_inline_payload():
    key = bytes(range(96, 128))
    spec = KeySpec("test_key", key)
    fragments = _fragment_index(key)
    payload_start = 96
    base = payload_start - 32
    data = bytearray(b"n" * 192)
    data[base:base + 24] = struct.pack("<QQQ", 1, id(bytearray), len(key))
    data[payload_start:payload_start + len(key)] = key
    scan = scan_region(
        bytes(data), process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    shapes = scan["exact_hits"][0]["allocation_context"]["inside_cpython_object_payload_shape"]
    assert shapes == []


def test_tuple_header_allocation_boundary_inference():
    key = bytes(range(160, 192))
    spec = KeySpec("test_key", key)
    fragments = _fragment_index(key)
    hit_pos = 96
    tuple_base = hit_pos - 32
    data = bytearray(b"n" * 160)
    data[tuple_base:tuple_base + 32] = struct.pack(
        "<QQQQ", 1, id(tuple), 1, 0)
    data[hit_pos:hit_pos + 32] = key
    scan = scan_region(
        bytes(data), process_file="core.p0.gz", member="regions/00000_x_rw-p.bin",
        region={"start": 0, "end": len(data), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    context = scan["exact_hits"][0]["allocation_context"]
    tuple_headers = [
        h for h in context["nearby_cpython_object_headers"]
        if h["object_type"] == "tuple"
    ]
    assert tuple_headers
    assert tuple_headers[0]["hit_allocation_relation"] == "hit_starts_at_next_allocation_boundary"
    assert tuple_headers[0]["hit_payload_relation"] == "hit_starts_immediately_after_payload"


def test_scan_capture_reports_counts_without_serializing_key_material(tmp_path):
    key = bytes(range(128, 160))
    spec = KeySpec("test_key", key)
    payload = b"n" * 55 + key[4:12] + b"m" * 20 + key.hex().encode("ascii")
    mem = tmp_path / "capture-test" / "memory"
    mem.mkdir(parents=True)
    index = {
        "schema": "nx-crypto-v2-memory-capture/v1",
        "capture": "memory-freeze",
        "method": "test",
        "artifact": "synthetic",
        "artifact_sha256": "0" * 64,
        "launch_to_capture_s": 0.1,
        "delay_arg": 0.1,
        "wait_marker": str(tmp_path / "marker-file"),
        "post_marker_delay": None,
        "frozen_pids": [123],
        "processes": [{
            "pid": 123,
            "errors": [],
            "cmdline": "synthetic",
            "dumped_total": len(payload),
            "file": "core.p0.gz",
            "gz_size": 0,
            "regions": [{
                "start": 4096,
                "end": 4096 + len(payload),
                "perms": "rw-p",
                "path": str(tmp_path / "python3.13"),
                "offset": "00000000",
                "dumped_bytes": len(payload),
            }],
        }],
    }
    (mem / "core_index.json").write_text(json.dumps(index), encoding="utf-8")
    with gzip.open(mem / "core.p0.gz", "wb") as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            info = tarfile.TarInfo("regions/00000_0000000000001000-0000000000002000_rw-p.bin")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    result = scan_capture(tmp_path / "capture-test", [spec])
    assert result["scan_totals"]["partial_only_fragment_hits"] == 1
    assert result["scan_totals"]["transformed_hits"] == 1
    assert result["wait_marker"] == "<operator-local>/marker-file"
    assert set(result["artifact_hashes"]) == {"memory/core.p0.gz", "memory/core_index.json"}
    assert all(len(rec["sha256"]) == 64 and rec["size"] > 0
               for rec in result["artifact_hashes"].values())
    rendered = json.dumps(result)
    assert key.hex() not in rendered
    assert base64.b64encode(key).decode("ascii") not in rendered
    assert "0000000000001000" not in rendered
    assert str(tmp_path) not in rendered
    assert all(hit["region_path"] == "python3.13"
               for hit in result["hit_details_capped"])


def test_committed_unbound_context_scan_evidence_is_consistent():
    report = json.loads((
        Path(__file__).resolve().parents[1] /
        "docs/evidence/crypto_profile_v2/memory_capture_context_scan.json"
    ).read_text())
    assert report["schema"] == "nx-crypto-v2-memory-context-scan/v1"
    rendered = json.dumps(report)
    assert "/home/" not in rendered
    assert "absmax-tmp" not in rendered
    assert report["positive_control"]["pass"] is True
    assert report["method"]["operator_paths_redacted_to_basenames"] is True
    assert report["method"]["scanner_python_version"]
    assert len(report["captures"]) == 15
    aggregate = report["aggregate"]
    assert aggregate["bytes_scanned"] == 1651920896
    assert aggregate["members_scanned"] == 4348
    assert aggregate["secret_exact_hits"] == 21
    assert aggregate["secret_transformed_hits"] == 0
    assert aggregate["fragment_hits"] == 525
    assert aggregate["partial_only_fragment_hits"] == 0
    assert aggregate["encoded_fragment_hits"] == 0
    assert aggregate["partial_only_encoded_fragment_hits"] == 0
    assert aggregate["captures_with_partial_only_encoded_fragment_hits"] == 0
    assert aggregate["hit_details_truncated_captures"] == 0
    assert report["method"]["encoded_fragment_width_bytes"]["hex_lower"] == 16
    assert report["method"]["encoded_fragment_width_bytes"]["base64"] == 12
    assert "hex_utf16le" in report["method"]["additional_full_copy_representations"]
    assert report["positive_control"]["partial_only_encoded_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_encoded_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_fragment_detected"] is True
    assert report["positive_control"]["utf16_hex_copy_detected"] is True
    assert report["positive_control"]["all_scanned_full_copy_transforms_detected"] is True
    assert report["positive_control"]["missing_full_copy_transforms"] == []
    assert report["positive_control"]["partial_only_independent_base64_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_independent_base64_fragment_detected"] is True
    assert report["positive_control"]["partial_only_independent_base64url_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_independent_base64url_fragment_detected"] is True
    assert report["method"]["capture_archive_hashes_included"] is True
    assert report["method"]["artifact_hash_paths_relative_to_capture_dir"] is True
    assert report["method"]["key_schedule_or_intermediate_state_examined"] is False
    assert report["method"]["utf16_utf32_overlapping_encoded_fragments_examined"] is False
    assert report["method"]["independent_raw_fragment_base64_base64url_examined"] is True
    assert any("independent padded base64/base64url" in item
               for item in report["method"]["encoded_fragment_bases"])
    assert report["method"]["reversed_encoded_full_copy_range_classification"] is False
    assert report["method"]["provisioning_input_residue_examined"] is False
    assert "not a scan target" in report["method"]["provisioning_input_use"]
    assert "compressed/encrypted copies" in report["method"]["unexamined_full_copy_representations"]
    assert "UTF-16/UTF-32 overlapping encoded fragments" in report["method"]["unexamined_partial_representations"]
    assert "encoded fragments shorter than the configured widths" in report["method"]["unexamined_partial_representations"]
    assert report["method"]["scanner_python_executable_elf_type"] == "ET_EXEC"
    assert aggregate["per_label"]["root_prk"]["exact_hits"] == 11
    assert aggregate["per_label"]["purpose_key:linux"]["exact_hits"] == 10
    assert "raw_key" not in aggregate["per_label"]
    for capture in report["captures"]:
        assert "memory/core_index.json" in capture["artifact_hashes"]
        assert any(name.startswith("memory/core.p") for name in capture["artifact_hashes"])
        assert all(not name.startswith("/") for name in capture["artifact_hashes"])
        assert all(len(rec["sha256"]) == 64 and rec["size"] > 0
                   for rec in capture["artifact_hashes"].values())
        totals = capture["scan_totals"]
        if capture["wait_marker"] or (capture["delay_arg"] or 0) >= 0.55:
            assert totals["secret_exact_hits"] == 0
            assert totals["fragment_hits"] == 0
        else:
            assert totals["secret_exact_hits"] >= 1
        for hit in capture["hit_details_capped"]:
            if hit.get("secret") and hit["kind"] == "exact_raw":
                context = hit["allocation_context"]
                assert context["offset_mod16"] == 0
                assert any(
                    item["relation"] == "hit_starts_at_next_allocation_boundary"
                    for item in context["allocation_boundary_relationships"]
                )


def test_committed_production_context_scan_evidence_is_consistent():
    report = json.loads((
        Path(__file__).resolve().parents[1] /
        "docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json"
    ).read_text())
    assert report["schema"] == "nx-crypto-v2-memory-context-scan/v1"
    rendered = json.dumps(report)
    assert "/home/" not in rendered
    assert "absmax-tmp" not in rendered
    assert report["positive_control"]["pass"] is True
    assert report["method"]["operator_paths_redacted_to_basenames"] is True
    assert report["method"]["scanner_python_version"]
    assert len(report["captures"]) == 3
    aggregate = report["aggregate"]
    assert aggregate["bytes_scanned"] == 331374592
    assert aggregate["members_scanned"] == 868
    assert aggregate["secret_exact_hits"] == 4
    assert aggregate["secret_transformed_hits"] == 0
    assert aggregate["fragment_hits"] == 100
    assert aggregate["partial_only_fragment_hits"] == 0
    assert aggregate["encoded_fragment_hits"] == 0
    assert aggregate["partial_only_encoded_fragment_hits"] == 0
    assert aggregate["captures_with_partial_only_encoded_fragment_hits"] == 0
    assert aggregate["hit_details_truncated_captures"] == 0
    assert report["method"]["encoded_fragment_width_bytes"]["hex_lower"] == 16
    assert report["method"]["encoded_fragment_width_bytes"]["base64"] == 12
    assert report["positive_control"]["partial_only_encoded_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_encoded_fragment_detected"] is True
    assert report["positive_control"]["all_scanned_full_copy_transforms_detected"] is True
    assert report["positive_control"]["partial_only_independent_base64_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_independent_base64_fragment_detected"] is True
    assert report["positive_control"]["partial_only_independent_base64url_fragment_detected"] is True
    assert report["positive_control"]["partial_only_reversed_independent_base64url_fragment_detected"] is True
    assert report["method"]["capture_archive_hashes_included"] is True
    assert report["method"]["artifact_hash_paths_relative_to_capture_dir"] is True
    assert report["method"]["key_schedule_or_intermediate_state_examined"] is False
    assert report["method"]["utf16_utf32_overlapping_encoded_fragments_examined"] is False
    assert report["method"]["independent_raw_fragment_base64_base64url_examined"] is True
    assert any("independent padded base64/base64url" in item
               for item in report["method"]["encoded_fragment_bases"])
    assert report["method"]["reversed_encoded_full_copy_range_classification"] is False
    assert report["method"]["provisioning_input_residue_examined"] is False
    assert "not a scan target" in report["method"]["provisioning_input_use"]
    by_name = {Path(c["capture_dir"]).name: c for c in report["captures"]}
    assert by_name["capture-035"]["scan_totals"]["secret_exact_hits"] == 2
    assert by_name["capture-045"]["scan_totals"]["secret_exact_hits"] == 2
    assert by_name["capture-marker"]["scan_totals"]["secret_exact_hits"] == 0
    assert by_name["capture-marker"]["scan_totals"]["fragment_hits"] == 0
    for capture in report["captures"]:
        assert "memory/core_index.json" in capture["artifact_hashes"]
        assert any(name.startswith("memory/core.p") for name in capture["artifact_hashes"])
        assert all(not name.startswith("/") for name in capture["artifact_hashes"])
        assert all(len(rec["sha256"]) == 64 and rec["size"] > 0
                   for rec in capture["artifact_hashes"].values())
        for hit in capture["hit_details_capped"]:
            if hit.get("secret") and hit["kind"] == "exact_raw":
                context = hit["allocation_context"]
                assert context["offset_mod16"] == 0
                assert any(
                    item["relation"] == "hit_starts_at_next_allocation_boundary"
                    for item in context["allocation_boundary_relationships"]
                )
