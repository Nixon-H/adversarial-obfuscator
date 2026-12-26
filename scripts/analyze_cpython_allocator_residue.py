#!/usr/bin/env python3
"""Analyze controlled CPython allocator-liveness/residue memory captures.

The companion probe (`scripts/cpython_allocator_residue_probe.py`) constructs a
synthetic public 32-byte key at runtime, arranges controlled live/freed/wiped
object states, records object addresses in operator-local scratch state, and is
captured with `scripts/crypto_v2_memory_capture.py`.  This analyzer scans the
captures for the exact synthetic key and classifies bounded object-header and
allocation-alignment evidence.

The report intentionally omits key bytes, capture bytes and absolute virtual
addresses.  Object addresses are used only inside the analyzer to decide
whether a hit is the probe-recorded object payload.  Header interpretation is
CPython-version-specific shape evidence, not a complete allocator proof.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import struct
import sys
import tarfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.analyze_crypto_v2_memory_context import (  # noqa: E402
    _mapping_class,
    _public_mapping_path,
)

KEY_LEN = 32
KEY = bytes([(i * 31 + 17) % 256 for i in range(KEY_LEN)])
BYTES_PAYLOAD_OFFSET = 32
QP1 = (1 << 64) - 1


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _hexint(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value, 16)
    except (TypeError, ValueError):
        return None


def _find_all(data: bytes, needle: bytes) -> list[int]:
    out = []
    pos = 0
    while True:
        hit = data.find(needle, pos)
        if hit < 0:
            return out
        out.append(hit)
        pos = hit + 1


def _header_shape(data: bytes, pos: int, bytes_type: int | None) -> dict:
    base = pos - BYTES_PAYLOAD_OFFSET
    if base < 0 or pos > len(data):
        return {"header_available": False}
    raw = data[base:pos]
    if len(raw) != BYTES_PAYLOAD_OFFSET:
        return {"header_available": False}
    refcount, type_ptr, length, hash_value = struct.unpack("<QQQQ", raw)
    return {
        "header_available": True,
        "refcount_zero": refcount == 0,
        "refcount_positive_plausible": 0 < refcount < (1 << 40),
        "type_matches_probe_bytes_type": bytes_type is not None and type_ptr == bytes_type,
        "length_matches_key_len": length == KEY_LEN,
        "hash_field_negative_one": hash_value == QP1,
    }


def classify_hit(*, header: dict, matches_recorded_payload: bool, object_kind: str) -> str:
    if matches_recorded_payload and object_kind == "bytes":
        if (header.get("type_matches_probe_bytes_type")
                and header.get("length_matches_key_len")
                and header.get("refcount_positive_plausible")):
            return "recorded_live_bytes_object_shape"
        if (header.get("type_matches_probe_bytes_type")
                and header.get("length_matches_key_len")
                and header.get("refcount_zero")):
            return "recorded_freed_bytes_residue_shape"
        return "recorded_bytes_payload_unclassified_header"
    if matches_recorded_payload and object_kind == "bytearray":
        return "recorded_bytearray_buffer_payload"
    if (header.get("type_matches_probe_bytes_type")
            and header.get("length_matches_key_len")
            and header.get("refcount_positive_plausible")):
        return "unrecorded_live_bytes_object_shape"
    if (header.get("type_matches_probe_bytes_type")
            and header.get("length_matches_key_len")
            and header.get("refcount_zero")):
        return "unrecorded_freed_bytes_residue_shape"
    return "unclassified_copy_or_residue"


def scan_capture(capture_dir: Path, *, detail_cap: int = 64) -> dict:
    capture_dir = capture_dir.resolve()
    mem = capture_dir / "memory"
    index = json.loads((mem / "core_index.json").read_text(encoding="utf-8"))
    state_path = capture_dir / "scratch" / "probe_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    bytes_type = _hexint(state.get("bytes_type_id_hex"))
    recorded_payload = _hexint(state.get("payload_addr_hex"))
    object_kind = state.get("object_kind", "")

    totals = {
        "exact_key_hits": 0,
        "hits_at_recorded_payload": 0,
        "hits_elsewhere": 0,
        "members_scanned": 0,
        "bytes_scanned": 0,
    }
    classifications = defaultdict(int)
    details = []
    truncated = False
    for proc in index.get("processes", []):
        filename = proc.get("file", "")
        regions = proc.get("regions", [])
        if not filename:
            continue
        with gzip.open(mem / filename, "rb") as fh, tarfile.open(fileobj=fh, mode="r|") as tar:
            for member in tar:
                if not member.isfile() or not member.name.startswith("regions/"):
                    continue
                extracted = tar.extractfile(member)
                if extracted is None:
                    continue
                data = extracted.read()
                if not data:
                    continue
                totals["members_scanned"] += 1
                totals["bytes_scanned"] += len(data)
                try:
                    region_index = int(member.name.split("/", 1)[-1].split("_", 1)[0], 10)
                except ValueError:
                    region_index = -1
                region = regions[region_index] if 0 <= region_index < len(regions) else {}
                region_start = int(region.get("start", 0))
                for pos in _find_all(data, KEY):
                    totals["exact_key_hits"] += 1
                    absolute = region_start + pos
                    matches_recorded = recorded_payload is not None and absolute == recorded_payload
                    if matches_recorded:
                        totals["hits_at_recorded_payload"] += 1
                    else:
                        totals["hits_elsewhere"] += 1
                    header = _header_shape(data, pos, bytes_type)
                    classification = classify_hit(
                        header=header,
                        matches_recorded_payload=matches_recorded,
                        object_kind=object_kind,
                    )
                    classifications[classification] += 1
                    if len(details) < detail_cap:
                        details.append({
                            "process_file": filename,
                            "region_index": region_index,
                            "region_size": int(region.get("end", 0) - region.get("start", 0)) if region else len(data),
                            "region_perms": region.get("perms", ""),
                            "region_path": _public_mapping_path(region.get("path", "")),
                            "mapping_class": _mapping_class(region.get("perms", ""), region.get("path", "")),
                            "offset_in_region": pos,
                            "offset_in_region_mod16": pos % 16,
                            "absolute_address_mod16": absolute % 16,
                            "matches_recorded_payload": matches_recorded,
                            "bytes_header_shape": header,
                            "classification": classification,
                        })
                    else:
                        truncated = True

    artifact_hashes = {}
    for proc in index.get("processes", []):
        filename = proc.get("file", "")
        path = mem / filename
        if filename and path.exists():
            artifact_hashes["memory/" + filename] = {
                "sha256": _sha256(path),
                "size": path.stat().st_size,
            }
    for relname, path in (("memory/core_index.json", mem / "core_index.json"),
                          ("scratch/probe_state.json", state_path)):
        if path.exists():
            artifact_hashes[relname] = {
                "sha256": _sha256(path),
                "size": path.stat().st_size,
            }
    wait_marker = index.get("wait_marker")
    if wait_marker and str(wait_marker).startswith("/"):
        wait_marker = "<operator-local>/" + Path(str(wait_marker)).name
    return {
        "capture_dir": capture_dir.name,
        "phase": state.get("phase"),
        "python_version": state.get("python_version"),
        "object_kind": object_kind or None,
        "state_written_before_free": bool(state.get("state_written_before_free", False)),
        "state_written_before_wipe": bool(state.get("state_written_before_wipe", False)),
        "gc_after_free": state.get("gc_after_free"),
        "freed_before_marker": bool(state.get("freed_before_marker", False)),
        "wiped_before_marker": bool(state.get("wiped_before_marker", False)),
        "reuse_allocation_count": state.get("reuse_allocation_count", 0),
        "kept_live_type": state.get("kept_live_type"),
        "launch_to_capture_s": index.get("launch_to_capture_s"),
        "post_marker_delay": index.get("post_marker_delay"),
        "wait_marker": wait_marker,
        "frozen_processes": len(index.get("frozen_pids", [])),
        "regions_total": sum(len(p.get("regions", [])) for p in index.get("processes", [])),
        "dumped_bytes_total": sum(p.get("dumped_total", 0) for p in index.get("processes", [])),
        "scan_totals": totals,
        "classifications": dict(sorted(classifications.items())),
        "hit_details_capped": details,
        "hit_details_truncated": truncated,
        "artifact_hashes": artifact_hashes,
    }


def aggregate(captures: list[dict]) -> dict:
    phases = defaultdict(lambda: {
        "capture_count": 0,
        "exact_key_hit_counts": [],
        "hits_at_recorded_payload_counts": [],
        "captures_with_exact_key_hits": 0,
        "captures_with_recorded_payload_hits": 0,
        "classification_totals": defaultdict(int),
    })
    out = {
        "capture_count": len(captures),
        "exact_key_hits": 0,
        "hits_at_recorded_payload": 0,
        "hits_elsewhere": 0,
        "bytes_scanned": 0,
        "members_scanned": 0,
    }
    for cap in captures:
        totals = cap.get("scan_totals", {})
        for name in ("exact_key_hits", "hits_at_recorded_payload", "hits_elsewhere", "bytes_scanned", "members_scanned"):
            out[name] += int(totals.get(name, 0))
        ph = phases[cap.get("phase")]
        ph["capture_count"] += 1
        hits = int(totals.get("exact_key_hits", 0))
        recorded = int(totals.get("hits_at_recorded_payload", 0))
        ph["exact_key_hit_counts"].append(hits)
        ph["hits_at_recorded_payload_counts"].append(recorded)
        ph["captures_with_exact_key_hits"] += bool(hits)
        ph["captures_with_recorded_payload_hits"] += bool(recorded)
        for name, count in cap.get("classifications", {}).items():
            ph["classification_totals"][name] += int(count)
    for ph in phases.values():
        ph["captures_with_exact_key_hits"] = int(ph["captures_with_exact_key_hits"])
        ph["captures_with_recorded_payload_hits"] = int(ph["captures_with_recorded_payload_hits"])
        ph["classification_totals"] = dict(sorted(ph["classification_totals"].items()))
    out["phases"] = dict(sorted(phases.items()))
    return out


def control_assessment(captures: list[dict]) -> dict:
    by_phase = defaultdict(list)
    for cap in captures:
        by_phase[cap.get("phase")].append(cap)

    def all_caps(phase, pred):
        rows = by_phase.get(phase, [])
        return bool(rows) and all(pred(c) for c in rows)

    return {
        "never_allocated_negative_control_zero_hits": all_caps(
            "never_allocated", lambda c: c["scan_totals"]["exact_key_hits"] == 0),
        "live_bytes_positive_control_recorded_hit": all_caps(
            "live_bytes", lambda c: c["scan_totals"]["hits_at_recorded_payload"] >= 1),
        "live_bytes_header_shape_observed": all_caps(
            "live_bytes", lambda c: c["classifications"].get("recorded_live_bytes_object_shape", 0) >= 1),
        "live_bytearray_positive_control_recorded_hit": all_caps(
            "live_bytearray", lambda c: c["scan_totals"]["hits_at_recorded_payload"] >= 1),
        "freed_minimal_residue_observed_in_all_captures": all_caps(
            "freed_bytes_minimal", lambda c: c["classifications"].get("recorded_freed_bytes_residue_shape", 0) >= 1),
        "freed_gc_residue_observed_in_all_captures": all_caps(
            "freed_bytes_gc", lambda c: c["classifications"].get("recorded_freed_bytes_residue_shape", 0) >= 1),
        "reuse_phase_zero_exact_key_hits_in_all_captures": all_caps(
            "freed_bytes_reused", lambda c: c["scan_totals"]["exact_key_hits"] == 0),
        "wiped_live_bytearray_zero_hits": all_caps(
            "wiped_live_bytearray", lambda c: c["scan_totals"]["exact_key_hits"] == 0),
        "wiped_freed_bytearray_zero_hits": all_caps(
            "wiped_freed_bytearray", lambda c: c["scan_totals"]["exact_key_hits"] == 0),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dirs", nargs="+")
    ap.add_argument("--probe", default=str(ROOT / "scripts" / "cpython_allocator_residue_probe.py"))
    ap.add_argument("--out", default="")
    ap.add_argument("--detail-cap", type=int, default=64)
    args = ap.parse_args()

    probe = Path(args.probe).resolve()
    captures = [scan_capture(Path(d), detail_cap=args.detail_cap) for d in args.capture_dirs]
    result = {
        "schema": "cpython-allocator-residue-scan/v1",
        "probe_script": probe.name,
        "probe_script_sha256": _sha256(probe),
        "key_length_bytes": KEY_LEN,
        "key_derivation": "synthetic public bytes((i * 31 + 17) mod 256 for i in range(32)); key bytes not published",
        "method": {
            "exact_key_only": True,
            "bytes_object_payload_offset_bytes": BYTES_PAYLOAD_OFFSET,
            "header_interpretation": "CPython 3.13 64-bit inline bytes-object shape; not a complete allocator proof",
            "absolute_addresses_published": False,
            "key_bytes_published": False,
            "capture_bytes_published": False,
            "operator_paths_redacted_to_basenames": True,
            "artifact_hash_paths_relative_to_capture_dir": True,
            "hit_detail_cap_per_capture": args.detail_cap,
        },
        "captures": captures,
        "aggregate": aggregate(captures),
        "control_assessment": control_assessment(captures),
    }
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
