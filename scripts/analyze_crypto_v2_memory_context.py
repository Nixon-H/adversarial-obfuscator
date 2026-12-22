#!/usr/bin/env python3
"""Context-aware nx-crypto-v2 memory-capture scanner.

This extends the original exact-byte/non-overlapping-fragment scan with:

* all overlapping 8-byte key fragments, forward and reversed;
* common transformed copies (lower/upper hex, base64, base64url, reversed raw);
* per-region mapping metadata (permissions/path/size) and bounded hit offsets;
* a conservative CPython object-shaped-header/allocation-shape heuristic.

The report contains labels, counts, mapping metadata, offsets inside captured
regions and boolean alignment/context facts only.  It never prints key bytes,
capture bytes, or absolute virtual addresses.  Allocation labels are heuristic
shape evidence, not proof that a byte range was live, freed, or copied by a
particular CPython operation.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import struct
import sys
import tarfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.core.np_safe import HAS_NUMPY, np  # noqa: E402
from scripts.analyze_crypto_v2_memory_capture import _expected_keys  # noqa: E402


@dataclass(frozen=True)
class KeySpec:
    label: str
    value: bytes
    secret: bool = True


@dataclass(frozen=True)
class FragmentSpec:
    label: str
    key_offset: int
    orientation: str


def _key_specs(exp: dict) -> list[KeySpec]:
    specs = [
        KeySpec("root_prk", bytes(exp["root_prk"])),
        KeySpec("raw_key", bytes(exp["raw_key"])),
    ]
    for platform, key in sorted(exp.get("purpose_keys", {}).items()):
        specs.append(KeySpec("purpose_key:" + str(platform), bytes(key)))
    specs.append(KeySpec("application_marker_component",
                         b"V2_CAPTURE_PAYLOAD_RUNNING", secret=False))
    return specs


def _transformations(spec: KeySpec) -> dict[str, bytes]:
    raw = spec.value
    if not raw:
        return {}
    out = {
        "exact_raw": raw,
        "reversed_raw": raw[::-1],
    }
    if len(raw) >= 16:
        hx = raw.hex().encode("ascii")
        out.update({
            "hex_lower": hx,
            "hex_upper": hx.upper(),
            "base64": base64.b64encode(raw),
            "base64url": base64.urlsafe_b64encode(raw),
        })
    return out


def _find_all(data: bytes | memoryview, needle: bytes, cap: int = 256) -> list[int]:
    if not needle:
        return []
    out = []
    start = 0
    view = bytes(data) if isinstance(data, memoryview) else data
    while len(out) < cap:
        pos = view.find(needle, start)
        if pos < 0:
            break
        out.append(pos)
        start = pos + 1
    return out


def _sorted_prefixes(patterns: list[bytes]):
    vals = [int.from_bytes(p[:4], "little") for p in patterns if len(p) >= 8]
    return np.array(sorted(set(vals)), dtype="<u4")


def scan_overlapping_fragments(data: bytes | memoryview,
                               fragments: dict[bytes, list[FragmentSpec]],
                               *, cap: int = 65536,
                               chunk_positions: int = 4 * 1024 * 1024) -> list[tuple[int, bytes]]:
    """Find all overlapping 8-byte fragments using numpy uint32 prefixes.

    ``data`` is scanned in bounded chunks.  A strided unaligned uint32 view
    compares the first four bytes of every candidate window; candidate hits
    are then verified against the complete eight-byte fragment in Python.
    Returns ``(offset, fragment-bytes)`` pairs.  The exact bytes are internal
    verification state only; callers use them to recover labels and must never
    serialize them.
    """
    if len(data) < 8 or not fragments:
        return []
    if not HAS_NUMPY:
        # Small synthetic regions/tests can still be scanned correctly without
        # numpy.  Real capture scans remain gated in main() because this
        # byte-at-a-time reference path is too slow for hundred-megabyte cores.
        return scan_overlapping_fragments_reference(data, fragments, cap=cap)
    patterns = sorted(fragments)
    prefixes = _sorted_prefixes(patterns)
    if len(prefixes) == 0:
        return []
    hits: list[tuple[int, bytes]] = []
    limit = len(data) - 7  # first byte positions for complete 8-byte windows
    step = max(1024, chunk_positions)
    for chunk_start in range(0, limit, step):
        chunk_end = min(limit, chunk_start + step)
        # Include up to three trailing bytes so the last candidate position in
        # this chunk still has a complete four-byte prefix view.
        view_end = min(len(data), chunk_end + 3)
        buf = data[chunk_start:view_end]
        if len(buf) < 4:
            continue
        width = len(buf) - 3
        words = np.ndarray(shape=(width,), dtype="<u4", buffer=buf, strides=(1,))
        words = words[:chunk_end - chunk_start]
        if len(words) == 0:
            continue
        loc = np.searchsorted(prefixes, words)
        in_range = loc < len(prefixes)
        if not bool(in_range.any()):
            continue
        clipped = np.minimum(loc, len(prefixes) - 1)
        equal = in_range & (prefixes[clipped] == words)
        for local_pos in np.nonzero(equal)[0]:
            pos = chunk_start + int(local_pos)
            frag = bytes(data[pos:pos + 8])
            if len(frag) == 8 and frag in fragments:
                hits.append((pos, frag))
                if len(hits) >= cap:
                    hits.sort(key=lambda x: x[0])
                    return hits
    hits.sort(key=lambda x: x[0])
    return hits

def scan_overlapping_fragments_reference(data: bytes,
                                         fragments: dict[bytes, list[FragmentSpec]],
                                         *, cap: int = 65536) -> list[tuple[int, bytes]]:
    """Small, obviously correct fallback/reference implementation."""
    hits = []
    for pos in range(0, max(0, len(data) - 7)):
        frag = data[pos:pos + 8]
        if frag in fragments:
            hits.append((pos, frag))
            if len(hits) >= cap:
                break
    return hits


def build_fragment_index(specs: list[KeySpec], width: int = 8) -> dict[bytes, list[FragmentSpec]]:
    """Index every overlapping width-byte fragment of every key orientation."""
    out: dict[bytes, list[FragmentSpec]] = defaultdict(list)
    for spec in specs:
        if not spec.secret or len(spec.value) < width:
            continue
        for orientation, seq in (("forward", spec.value),
                                 ("reversed", spec.value[::-1])):
            for offset in range(0, len(seq) - width + 1):
                frag = bytes(seq[offset:offset + width])
                meta = FragmentSpec(spec.label, offset, orientation)
                if meta not in out[frag]:
                    out[frag].append(meta)
    return dict(out)


def _mapping_class(perms: str, path: str) -> str:
    if path == "[heap]":
        return "heap"
    if path == "[stack]":
        return "stack"
    if not path:
        if "rw" in perms:
            return "anonymous_rw"
        return "anonymous_other"
    if "python" in path:
        return "python_binary_or_lib_backed"
    return "file_or_named_backed"


def _qword(data: bytes, pos: int) -> int:
    if pos < 0 or pos + 8 > len(data):
        return 0
    return struct.unpack_from("<Q", data, pos)[0]


def infer_cpython_context(data: bytes, pos: int, sequence_offset: int = 0) -> dict:
    """Conservative local object-shape inference around a hit.

    The type addresses are process-layout heuristics.  They are useful for
    corroborating positive controls and allocation boundaries, but absence of
    a match is not evidence of absence and a match is not proof of liveness.
    """
    type_ptrs = {
        "str": id(str),
        "bytes": id(bytes),
        "bytearray": id(bytearray),
        # Tuple headers are useful allocation-boundary evidence even though
        # tuple payload entries are pointers, not byte strings.  They are not
        # used for inside-payload byte-shape matching below.
        "tuple": id(tuple),
    }
    payload_offsets = {"str": 40, "bytes": 32}
    payload_start = pos - max(0, sequence_offset)
    payload_matches = []
    for typ, type_ptr in type_ptrs.items():
        if typ not in payload_offsets:
            continue
        base = payload_start - payload_offsets[typ]
        if base < 0 or base + 48 > len(data):
            continue
        refcount = _qword(data, base)
        observed_type = _qword(data, base + 8)
        length = _qword(data, base + 16)
        end = payload_start + length
        if (observed_type == type_ptr and 0 < refcount < (1 << 40)
                and 0 < length <= (1 << 24) and end <= len(data)
                and payload_start <= pos < end):
            payload_matches.append({
                "object_type": typ,
                "object_size_bytes": int(length),
                "payload_offset_in_object": int(pos - payload_start),
                "header_to_hit_distance_bytes": int(pos - base),
            })
    nearby_headers = []
    boundary_relationships = []
    for distance in range(24, 129, 8):
        base = pos - distance
        if base < 0 or base + 24 > len(data):
            continue
        refcount = _qword(data, base)
        observed_type = _qword(data, base + 8)
        if not 0 < refcount < (1 << 40):
            continue
        for typ, type_ptr in type_ptrs.items():
            if observed_type != type_ptr:
                continue
            length = _qword(data, base + 16)
            # CPython compact-ASCII str/bytes object inline sizes.  These are
            # allocation-shape estimates only: unicode kind/state and allocator
            # size-class details are not recovered from the capture.
            payload_size = length
            if typ == "str":
                unrounded = 40 + length + 1
                inline_payload_offset = 40
            elif typ == "bytes":
                unrounded = 32 + length + 1
                inline_payload_offset = 32
            elif typ == "tuple":
                unrounded = 24 + (8 * length)
                inline_payload_offset = 24
                payload_size = 8 * length
            else:
                unrounded = 0
                inline_payload_offset = 32
            entry = {
                "object_type": typ,
                "distance_before_hit_bytes": distance,
            }
            if 0 < length <= (1 << 24) and unrounded:
                allocation_size = (unrounded + 15) // 16 * 16
                allocation_end = base + allocation_size
                payload_end = base + inline_payload_offset + payload_size
                if allocation_end == pos:
                    relation = "hit_starts_at_next_allocation_boundary"
                elif base <= pos < allocation_end:
                    relation = "hit_inside_object_allocation_span"
                else:
                    relation = "hit_outside_object_allocation_span"
                if payload_end == pos:
                    payload_relation = "hit_starts_immediately_after_payload"
                elif payload_end < pos:
                    payload_relation = "hit_after_payload_end"
                elif base + inline_payload_offset <= pos < payload_end:
                    payload_relation = "hit_inside_payload_span"
                else:
                    payload_relation = "hit_before_payload_span"
                entry.update({
                    "object_size_bytes_unrounded_estimate": int(unrounded),
                    "allocation_size_bytes_rounded16_estimate": int(allocation_size),
                    "hit_allocation_relation": relation,
                    "hit_payload_relation": payload_relation,
                })
                boundary_relationships.append({
                    "object_type": typ,
                    "distance_before_hit_bytes": distance,
                    "relation": relation,
                })
            nearby_headers.append(entry)
    return {
        "offset_mod16": pos % 16,
        "payload_start_mod16": payload_start % 16 if payload_start >= 0 else None,
        "inside_cpython_object_payload_shape": payload_matches,
        "nearby_cpython_object_headers": nearby_headers[:4],
        "allocation_boundary_relationships": boundary_relationships[:4],
        "heuristic": True,
    }


def _hit_record(*, label: str, kind: str, process_file: str, member: str,
                region: dict, data: bytes, pos: int, length: int,
                sequence_offset: int, extra: dict | None = None) -> dict:
    idx_text = member.split("/", 1)[-1].split("_", 1)[0]
    try:
        region_index = int(idx_text, 10)
    except ValueError:
        region_index = -1
    rec = {
        "label": label,
        "kind": kind,
        "process_file": process_file,
        "region_index": region_index,
        "region_size": int(region.get("end", 0) - region.get("start", 0)) if region else len(data),
        "region_perms": region.get("perms", "") if region else "",
        "region_path": region.get("path", "") if region else "",
        "mapping_class": _mapping_class(region.get("perms", "") if region else "",
                                        region.get("path", "") if region else ""),
        "offset_in_region": pos,
        "hit_length": length,
        "sequence_offset": sequence_offset,
        "allocation_context": infer_cpython_context(data, pos, sequence_offset),
    }
    if extra:
        rec.update(extra)
    return rec


def scan_region(data: bytes, *, process_file: str, member: str, region: dict,
                specs: list[KeySpec], fragment_index: dict[bytes, list[FragmentSpec]]) -> dict:
    exact_hits = []
    transformed_hits = []
    transformed_ranges = []
    for spec in specs:
        for transform, needle in _transformations(spec).items():
            positions = _find_all(data, needle)
            for pos in positions:
                kind = "exact_raw" if transform == "exact_raw" else "transformed_copy"
                rec = _hit_record(
                    label=spec.label, kind=kind, process_file=process_file,
                    member=member, region=region, data=data, pos=pos,
                    length=len(needle), sequence_offset=0,
                    extra={"transform": transform, "secret": spec.secret})
                if transform == "exact_raw":
                    exact_hits.append(rec)
                else:
                    transformed_hits.append(rec)
                if spec.secret and transform in {"exact_raw", "reversed_raw"}:
                    transformed_ranges.append((spec.label, pos, pos + len(needle), transform))
    fragment_hits = []
    raw_fragment_hits = scan_overlapping_fragments(data, fragment_index)
    for pos, frag in raw_fragment_hits:
        metas = fragment_index[frag]
        for meta in metas:
            contained = any(
                label == meta.label and pos >= start and pos + 8 <= end
                for label, start, end, _transform in transformed_ranges)
            rec = _hit_record(
                label=meta.label, kind="overlapping_fragment",
                process_file=process_file, member=member, region=region,
                data=data, pos=pos, length=8,
                sequence_offset=meta.key_offset,
                extra={
                    "fragment_width_bytes": 8,
                    "key_offset": meta.key_offset,
                    "orientation": meta.orientation,
                    "contained_in_full_raw_copy": bool(contained),
                    "secret": True,
                })
            fragment_hits.append(rec)
    return {
        "exact_hits": exact_hits,
        "transformed_hits": transformed_hits,
        "fragment_hits": fragment_hits,
    }


def positive_control() -> dict:
    """Non-vacuity control with a public synthetic key, run before captures."""
    key = bytes(range(32))
    spec = KeySpec("positive_control_key", key)
    fragments = build_fragment_index([spec])
    noise_a = bytes((i * 17 + 3) % 256 for i in range(251))
    noise_b = bytes((i * 29 + 5) % 256 for i in range(197))
    exact_region = noise_a + key + noise_b
    exact_scan = scan_region(
        exact_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(exact_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    overlapping_positions = sorted({h["offset_in_region"] - len(noise_a)
                                    for h in exact_scan["fragment_hits"]
                                    if h["orientation"] == "forward"})
    transformed_region = noise_a + key[::-1] + noise_b + key.hex().encode("ascii") + base64.b64encode(key)
    transformed_scan = scan_region(
        transformed_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(transformed_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    transforms = {h["transform"] for h in transformed_scan["transformed_hits"]}
    partial_region = noise_a + key[9:17] + noise_b
    partial_scan = scan_region(
        partial_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(partial_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    fast = sorted(scan_overlapping_fragments(exact_region, fragments))
    ref = sorted(scan_overlapping_fragments_reference(exact_region, fragments))
    result = {
        "expected_overlapping_positions": 25,
        "observed_overlapping_positions": len([p for p in overlapping_positions if 0 <= p <= 24]),
        "overlapping_positions_match_reference": fast == ref,
        "exact_full_copy_detected": len(exact_scan["exact_hits"]) == 1,
        "reversed_copy_detected": "reversed_raw" in transforms,
        "hex_copy_detected": "hex_lower" in transforms,
        "base64_copy_detected": "base64" in transforms,
        "partial_only_fragment_detected": any(
            h["key_offset"] == 9 and not h["contained_in_full_raw_copy"]
            for h in partial_scan["fragment_hits"]),
    }
    result["pass"] = all([
        result["observed_overlapping_positions"] == 25,
        result["overlapping_positions_match_reference"],
        result["exact_full_copy_detected"],
        result["reversed_copy_detected"],
        result["hex_copy_detected"],
        result["base64_copy_detected"],
        result["partial_only_fragment_detected"],
    ])
    return result

def _region_lookup(index: dict) -> dict[tuple[str, int], dict]:
    out = {}
    for proc in index.get("processes", []):
        filename = proc.get("file", "")
        for i, region in enumerate(proc.get("regions", [])):
            out[(filename, i)] = region
    return out


def scan_capture(capture_dir: Path, specs: list[KeySpec], *, detail_cap: int = 128) -> dict:
    mem = capture_dir / "memory"
    index = json.loads((mem / "core_index.json").read_text(encoding="utf-8"))
    lookup = _region_lookup(index)
    fragment_index = build_fragment_index(specs)
    totals = {
        "exact_hits": 0,
        "secret_exact_hits": 0,
        "transformed_hits": 0,
        "secret_transformed_hits": 0,
        "fragment_hits": 0,
        "partial_only_fragment_hits": 0,
        "members_scanned": 0,
        "bytes_scanned": 0,
    }
    per_label = defaultdict(lambda: {
        "exact_hits": 0,
        "transformed_hits": 0,
        "transforms_with_hits": [],
        "fragment_hits": 0,
        "partial_only_fragment_hits": 0,
        "partial_only_fragment_key_offsets": [],
        "processes_with_hits": [],
        "mapping_classes_with_hits": [],
    })
    details = []
    details_truncated = False
    for gz in sorted(mem.glob("core.p*.gz")):
        with gzip.open(gz, "rb") as fh, tarfile.open(fileobj=fh, mode="r|") as tar:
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
                idx_text = member.name.split("/", 1)[-1].split("_", 1)[0]
                try:
                    region_index = int(idx_text, 10)
                except ValueError:
                    region_index = -1
                region = lookup.get((gz.name, region_index), {})
                scan = scan_region(data, process_file=gz.name, member=member.name,
                                   region=region, specs=specs,
                                   fragment_index=fragment_index)
                all_hits = scan["exact_hits"] + scan["transformed_hits"] + scan["fragment_hits"]
                for rec in all_hits:
                    if rec["kind"] == "exact_raw":
                        totals["exact_hits"] += 1
                        if rec.get("secret"):
                            totals["secret_exact_hits"] += 1
                        per_label[rec["label"]]["exact_hits"] += 1
                    elif rec["kind"] == "transformed_copy":
                        totals["transformed_hits"] += 1
                        if rec.get("secret"):
                            totals["secret_transformed_hits"] += 1
                        lab = per_label[rec["label"]]
                        lab["transformed_hits"] += 1
                        if rec["transform"] not in lab["transforms_with_hits"]:
                            lab["transforms_with_hits"].append(rec["transform"])
                    else:
                        totals["fragment_hits"] += 1
                        lab = per_label[rec["label"]]
                        lab["fragment_hits"] += 1
                        if not rec["contained_in_full_raw_copy"]:
                            totals["partial_only_fragment_hits"] += 1
                            lab["partial_only_fragment_hits"] += 1
                            if rec["key_offset"] not in lab["partial_only_fragment_key_offsets"]:
                                lab["partial_only_fragment_key_offsets"].append(rec["key_offset"])
                    lab = per_label[rec["label"]]
                    if rec["process_file"] not in lab["processes_with_hits"]:
                        lab["processes_with_hits"].append(rec["process_file"])
                    if rec["mapping_class"] not in lab["mapping_classes_with_hits"]:
                        lab["mapping_classes_with_hits"].append(rec["mapping_class"])
                    if len(details) < detail_cap:
                        details.append(rec)
                    else:
                        details_truncated = True
    for lab in per_label.values():
        lab["transforms_with_hits"].sort()
        lab["partial_only_fragment_key_offsets"].sort()
        lab["processes_with_hits"].sort()
        lab["mapping_classes_with_hits"].sort()
    wait_marker = index.get("wait_marker")
    if wait_marker and str(wait_marker).startswith("/"):
        wait_marker = "<operator-local>/" + Path(str(wait_marker)).name
    return {
        # Store capture/artifact basenames rather than operator-local absolute
        # paths; hashes and counts identify the evidence without exposing the
        # operator's directory layout.
        "capture_dir": capture_dir.name,
        "launch_to_capture_s": index.get("launch_to_capture_s"),
        "delay_arg": index.get("delay_arg"),
        "wait_marker": wait_marker,
        "post_marker_delay": index.get("post_marker_delay"),
        "frozen_processes": len(index.get("frozen_pids", [])),
        "regions_total": sum(len(p.get("regions", [])) for p in index.get("processes", [])),
        "dumped_bytes_total": sum(p.get("dumped_total", 0) for p in index.get("processes", [])),
        "scan_totals": totals,
        "per_label": dict(sorted(per_label.items())),
        "hit_details_capped": details,
        "hit_details_truncated": details_truncated,
    }


def aggregate_captures(captures: list[dict]) -> dict:
    """Aggregate scan counters without exposing any captured byte content."""
    counter_names = [
        "exact_hits",
        "secret_exact_hits",
        "transformed_hits",
        "secret_transformed_hits",
        "fragment_hits",
        "partial_only_fragment_hits",
        "members_scanned",
        "bytes_scanned",
    ]
    out = {
        "capture_count": len(captures),
        "captures_with_secret_exact_hits": 0,
        "captures_with_secret_transformed_hits": 0,
        "captures_with_partial_only_fragment_hits": 0,
        "hit_details_truncated_captures": 0,
        "per_label": defaultdict(lambda: {
            "exact_hits": 0,
            "transformed_hits": 0,
            "fragment_hits": 0,
            "partial_only_fragment_hits": 0,
        }),
    }
    for name in counter_names:
        out[name] = 0
    for capture in captures:
        totals = capture.get("scan_totals", {})
        for name in counter_names:
            out[name] += int(totals.get(name, 0))
        if totals.get("secret_exact_hits", 0):
            out["captures_with_secret_exact_hits"] += 1
        if totals.get("secret_transformed_hits", 0):
            out["captures_with_secret_transformed_hits"] += 1
        if totals.get("partial_only_fragment_hits", 0):
            out["captures_with_partial_only_fragment_hits"] += 1
        if capture.get("hit_details_truncated"):
            out["hit_details_truncated_captures"] += 1
        for label, stats in capture.get("per_label", {}).items():
            lab = out["per_label"][label]
            for name in ("exact_hits", "transformed_hits", "fragment_hits",
                         "partial_only_fragment_hits"):
                lab[name] += int(stats.get(name, 0))
    out["per_label"] = dict(sorted(out["per_label"].items()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dirs", nargs="+")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--licence-material", default="")
    ap.add_argument("--seal-shard", default="")
    ap.add_argument("--table-shard", default="")
    ap.add_argument("--release-pin", default="")
    ap.add_argument("--detail-cap", type=int, default=128)
    args = ap.parse_args()
    if not HAS_NUMPY:
        raise SystemExit("numpy is required for the vectorized overlapping-fragment scan")
    artifact = Path(args.artifact).resolve()
    exp = _expected_keys(artifact, args)
    specs = _key_specs(exp)
    results = {
        "schema": "nx-crypto-v2-memory-context-scan/v1",
        "artifact": artifact.name,
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "artifact_profile": exp["values"].get("_NX_CRYPTO_PROFILE"),
        "artifact_split_bootstrap": exp["split_bootstrap"],
        "key_spec_count": len(specs),
        "purpose_key_count": len(exp["purpose_keys"]),
        "positive_control": positive_control(),
        "method": {
            "exact_raw": True,
            "reversed_raw": True,
            "hex_lower_upper": True,
            "base64_base64url": True,
            "overlapping_fragment_width_bytes": 8,
            "fragment_orientations": ["forward", "reversed"],
            "allocation_context": "heuristic CPython object-shape and alignment inference; not liveness proof",
            "scanner_python_version": ".".join(str(x) for x in sys.version_info[:3]),
            "exact_transform_hit_cap_per_needle_region": 256,
            "fragment_hit_cap_per_region": 65536,
            "hit_detail_cap_per_capture": args.detail_cap,
            "operator_paths_redacted_to_basenames": True,
            "raw_values_published": False,
            "numpy_vectorized": bool(HAS_NUMPY),
        },
        "captures": [],
    }
    for capture in args.capture_dirs:
        cap = Path(capture).resolve()
        results["captures"].append(scan_capture(cap, specs, detail_cap=args.detail_cap))
    results["aggregate"] = aggregate_captures(results["captures"])
    text = json.dumps(results, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
