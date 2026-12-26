#!/usr/bin/env python3
"""Context-aware nx-crypto-v2 memory-capture scanner.

This extends the original exact-byte/non-overlapping-fragment scan with:

* all overlapping 8-byte key fragments, forward and reversed;
* canonical full-key encoded overlapping fragments plus independent padded
  base64/base64url encodings of overlapping raw 8-byte fragments;
* common transformed copies (lower/upper/spaced/colon hex, base64,
  base64url, UTF-16/UTF-32 hex/base64 forms, reversed raw);
* per-capture SHA-256/size records for compressed capture archives and
  ``core_index.json``;
* per-region mapping metadata (permissions/path/size) and bounded hit offsets;
* a conservative CPython object-shaped-header/allocation-shape heuristic.

The report contains labels, counts, artifact hashes, mapping metadata, offsets
inside captured regions and boolean alignment/context facts only.  It never
prints key bytes, capture bytes, or absolute virtual addresses.  Allocation
labels are heuristic shape evidence, not proof that a byte range was live,
freed, or copied by a particular CPython operation.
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
    scan_fragments: bool = True


@dataclass(frozen=True)
class FragmentSpec:
    label: str
    key_offset: int
    orientation: str
    encoding: str = "raw"
    encoded_offset: int | None = None
    encoded_basis: str = "raw"


def _key_specs(exp: dict) -> list[KeySpec]:
    specs = [
        KeySpec("root_prk", bytes(exp["root_prk"])),
        KeySpec("raw_key", bytes(exp["raw_key"])),
    ]
    for platform, key in sorted(exp.get("purpose_keys", {}).items()):
        specs.append(KeySpec("purpose_key:" + str(platform), bytes(key)))
    for stage, key in sorted(exp.get("intermediate_prks", {}).items()):
        specs.append(KeySpec("intermediate_prk:" + str(stage), bytes(key)))
    scan_fragment_overrides = exp.get("provisioning_input_scan_fragments", {})
    secret_overrides = exp.get("provisioning_input_secret", {})
    for name, value in sorted(exp.get("provisioning_inputs", {}).items()):
        if value:
            scan_fragments = scan_fragment_overrides.get(
                name, name != "licence_token_json")
            secret = secret_overrides.get(name, True)
            specs.append(KeySpec("provisioning_input:" + str(name), bytes(value),
                                 secret=secret, scan_fragments=scan_fragments))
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
        b64 = base64.b64encode(raw)
        hx_text = hx.decode("ascii")
        b64_text = b64.decode("ascii")
        out.update({
            "hex_lower": hx,
            "hex_upper": hx.upper(),
            "base64": b64,
            "base64url": base64.urlsafe_b64encode(raw),
            # Bounded additional full-copy representations.  These are not
            # exhaustive: mixed-case hex, arbitrary whitespace/punctuation
            # wrapping, unpadded fragments, chunked encodings and nested or
            # secret-share-specific encodings remain outside exact matching.
            "hex_spaced": b" ".join(hx[i:i + 2] for i in range(0, len(hx), 2)),
            "hex_colon": b":".join(hx[i:i + 2] for i in range(0, len(hx), 2)),
            "hex_utf16le": hx_text.encode("utf-16le"),
            "hex_utf16be": hx_text.encode("utf-16be"),
            "hex_utf32le": hx_text.encode("utf-32le"),
            "hex_utf32be": hx_text.encode("utf-32be"),
            "base64_utf16le": b64_text.encode("utf-16le"),
            "base64_utf16be": b64_text.encode("utf-16be"),
            "base64_utf32le": b64_text.encode("utf-32le"),
            "base64_utf32be": b64_text.encode("utf-32be"),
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


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _elf_type(path: Path) -> str:
    """Return the ELF type of the scanner interpreter where available."""
    try:
        with path.open("rb") as f:
            ident = f.read(20)
        if len(ident) < 20 or ident[:4] != b"\x7fELF":
            return "unknown"
        endian = "<" if ident[5] == 1 else ">"
        e_type = struct.unpack(endian + "H", ident[16:18])[0]
        return {2: "ET_EXEC", 3: "ET_DYN"}.get(e_type, "unknown")
    except OSError:
        return "unknown"


def _sorted_prefixes(patterns: list[bytes]):
    vals = [int.from_bytes(p[:4], "little") for p in patterns if len(p) >= 8]
    return np.array(sorted(set(vals)), dtype="<u4")


def scan_overlapping_fragments(data: bytes | memoryview,
                               fragments: dict[bytes, list[FragmentSpec]],
                               *, cap: int = 65536,
                               chunk_positions: int = 4 * 1024 * 1024) -> list[tuple[int, bytes]]:
    """Find overlapping fragments using numpy uint32 prefixes.

    ``fragments`` may contain mixed fragment widths (minimum width currently
    eight bytes).  A strided unaligned uint32 view compares the first four
    bytes of every candidate window; candidate hits are then verified against
    the complete fragment in Python.  Returns ``(offset, fragment-bytes)``
    pairs.  The exact bytes are internal verification state only; callers use
    them to recover labels and must never serialize them.
    """
    if not fragments:
        return []
    widths = sorted({len(p) for p in fragments})
    min_width = min(widths)
    max_width = max(widths)
    if len(data) < min_width:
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
    limit = len(data) - min_width + 1  # first byte positions for complete minimum-width windows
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
            window = bytes(data[pos:pos + max_width])
            for frag_width in widths:
                if len(window) < frag_width:
                    continue
                frag = window[:frag_width]
                if frag in fragments:
                    hits.append((pos, frag))
                    if len(hits) >= cap:
                        hits.sort(key=lambda x: x[0])
                        return hits
    hits.sort(key=lambda x: x[0])
    return hits

def scan_overlapping_fragments_reference(data: bytes,
                                         fragments: dict[bytes, list[FragmentSpec]],
                                         *, cap: int = 65536) -> list[tuple[int, bytes]]:
    """Small, obviously correct mixed-width reference implementation."""
    if not fragments:
        return []
    widths = sorted({len(p) for p in fragments})
    min_width = min(widths)
    max_width = max(widths)
    hits = []
    for pos in range(0, max(0, len(data) - min_width + 1)):
        window = data[pos:pos + max_width]
        for frag_width in widths:
            if len(window) < frag_width:
                continue
            frag = window[:frag_width]
            if frag in fragments:
                hits.append((pos, frag))
                if len(hits) >= cap:
                    return hits
    return hits

def build_fragment_index(specs: list[KeySpec], width: int = 8) -> dict[bytes, list[FragmentSpec]]:
    """Index every overlapping width-byte fragment of every key orientation."""
    out: dict[bytes, list[FragmentSpec]] = defaultdict(list)
    for spec in specs:
        if not spec.secret or not spec.scan_fragments or len(spec.value) < width:
            continue
        for orientation, seq in (("forward", spec.value),
                                 ("reversed", spec.value[::-1])):
            for offset in range(0, len(seq) - width + 1):
                frag = bytes(seq[offset:offset + width])
                meta = FragmentSpec(spec.label, offset, orientation)
                if meta not in out[frag]:
                    out[frag].append(meta)
    return dict(out)


ENCODED_FRAGMENT_WIDTH_BYTES = {
    # Widths are chosen to keep incidental-match probability negligible over
    # the bounded capture corpus: 16 hex digits carry 64 bits and 12 base64
    # characters carry 72 bits.  Shorter partial encodings remain unexamined.
    "hex_lower": 16,
    "hex_upper": 16,
    "base64": 12,
    "base64url": 12,
}


def _encoded_fragment_forms(raw: bytes) -> dict[str, bytes]:
    if len(raw) < 16:
        return {}
    hx = raw.hex().encode("ascii")
    return {
        "hex_lower": hx,
        "hex_upper": hx.upper(),
        "base64": base64.b64encode(raw),
        "base64url": base64.urlsafe_b64encode(raw),
    }


def build_extended_fragment_index(specs: list[KeySpec], width: int = 8) -> dict[bytes, list[FragmentSpec]]:
    """Index raw and canonical encoded overlapping key fragments.

    Raw fragments retain the historical eight-byte width.  Full-key encoded
    fragments use wider transform-specific windows (see
    ENCODED_FRAGMENT_WIDTH_BYTES) because eight hex characters would carry
    only 32 bits and would be too collision-prone for hundred-megabyte capture
    scans.  The index also includes independent padded base64/base64url
    encodings of each overlapping eight-byte raw fragment.  ``key_offset`` is
    -1 for full-key encoded windows; their position is recorded as
    ``encoded_offset``.
    """
    out: dict[bytes, list[FragmentSpec]] = {
        frag: list(metas) for frag, metas in build_fragment_index(specs, width=width).items()
    }
    for spec in specs:
        if not spec.secret or not spec.scan_fragments:
            continue
        for encoding, encoded in _encoded_fragment_forms(spec.value).items():
            frag_width = ENCODED_FRAGMENT_WIDTH_BYTES[encoding]
            for orientation, seq in (("forward", encoded),
                                     ("reversed", encoded[::-1])):
                for offset in range(0, len(seq) - frag_width + 1):
                    frag = bytes(seq[offset:offset + frag_width])
                    meta = FragmentSpec(
                        spec.label, -1, orientation,
                        encoding=encoding, encoded_offset=offset,
                        encoded_basis="full_key_encoded_window")
                    if meta not in out.setdefault(frag, []):
                        out[frag].append(meta)
    for spec in specs:
        if not spec.secret or not spec.scan_fragments or len(spec.value) < width:
            continue
        for orientation, raw_seq in (("forward", spec.value),
                                     ("reversed", spec.value[::-1])):
            for key_offset in range(0, len(raw_seq) - width + 1):
                raw_frag = bytes(raw_seq[key_offset:key_offset + width])
                for encoding, encoder in (
                        ("base64", base64.b64encode),
                        ("base64url", base64.urlsafe_b64encode)):
                    frag = bytes(encoder(raw_frag))
                    meta = FragmentSpec(
                        spec.label, key_offset, orientation,
                        encoding=encoding, encoded_offset=0,
                        encoded_basis="independent_raw_fragment_encoding")
                    if meta not in out.setdefault(frag, []):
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


def _public_mapping_path(path: str) -> str:
    """Redact a memory-map path to a non-sensitive printable form."""
    if not path:
        return ""
    if path.startswith("[") and path.endswith("]"):
        return path
    return Path(path).name or "<redacted-path>"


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
        "region_path": _public_mapping_path(region.get("path", "") if region else ""),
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
    full_copy_ranges = []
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
                if spec.secret:
                    full_copy_ranges.append((spec.label, transform, pos, pos + len(needle)))
    fragment_hits = []
    raw_fragment_hits = scan_overlapping_fragments(data, fragment_index)
    for pos, frag in raw_fragment_hits:
        metas = fragment_index[frag]
        frag_len = len(frag)
        for meta in metas:
            if meta.encoding == "raw":
                contained = any(
                    label == meta.label and transform in {"exact_raw", "reversed_raw"}
                    and pos >= start and pos + frag_len <= end
                    for label, transform, start, end in full_copy_ranges)
                rec = _hit_record(
                    label=meta.label, kind="overlapping_fragment",
                    process_file=process_file, member=member, region=region,
                    data=data, pos=pos, length=frag_len,
                    sequence_offset=meta.key_offset,
                    extra={
                        "fragment_width_bytes": frag_len,
                        "key_offset": meta.key_offset,
                        "orientation": meta.orientation,
                        "encoding": "raw",
                        "contained_in_full_raw_copy": bool(contained),
                        "contained_in_full_copy": bool(contained),
                        "secret": True,
                    })
            else:
                contained = any(
                    label == meta.label and transform == meta.encoding
                    and pos >= start and pos + frag_len <= end
                    for label, transform, start, end in full_copy_ranges)
                rec = _hit_record(
                    label=meta.label, kind="encoded_fragment",
                    process_file=process_file, member=member, region=region,
                    data=data, pos=pos, length=frag_len,
                    sequence_offset=0,
                    extra={
                        "fragment_width_bytes": frag_len,
                        "key_offset": meta.key_offset,
                        "orientation": meta.orientation,
                        "encoding": meta.encoding,
                        "encoded_offset": meta.encoded_offset,
                        "encoded_basis": meta.encoded_basis,
                        "contained_in_full_encoded_copy": bool(contained),
                        "contained_in_full_copy": bool(contained),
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
    key = bytes((i * 31 + 17) % 256 for i in range(32))
    spec = KeySpec("positive_control_key", key)
    fragments = build_extended_fragment_index([spec])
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
    hx = key.hex().encode("ascii")
    hx_text = hx.decode("ascii")
    b64 = base64.b64encode(key)
    b64url = base64.urlsafe_b64encode(key)
    b64_text = b64.decode("ascii")
    b64url_text = b64url.decode("ascii")
    unicode_copies = []
    for encoding in ("utf-16le", "utf-16be", "utf-32le", "utf-32be"):
        unicode_copies.extend((
            hx_text.encode(encoding), b64_text.encode(encoding),
            b64url_text.encode(encoding)))
    transformed_region = (
        noise_a + key[::-1] + noise_b + hx + noise_b + hx.upper() + noise_b + b64 + noise_b
        + b64url + noise_b
        + b" ".join(hx[i:i + 2] for i in range(0, 64, 2)) + noise_b
        + b":".join(hx[i:i + 2] for i in range(0, 64, 2)) + noise_b
        + noise_b.join(unicode_copies)
    )
    transformed_scan = scan_region(
        transformed_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(transformed_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    transforms = {h["transform"] for h in transformed_scan["transformed_hits"]}
    partial_region = noise_a + key[9:17] + noise_b + key[::-1][9:17] + noise_b
    partial_scan = scan_region(
        partial_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(partial_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    encoded_partial_region = noise_a + hx[:16] + noise_b + hx[::-1][:16] + noise_b
    encoded_partial_scan = scan_region(
        encoded_partial_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(encoded_partial_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    independent_encoded_region = (
        noise_a + base64.b64encode(key[9:17]) + noise_b
        + base64.b64encode(key[::-1][9:17]) + noise_b
        + base64.urlsafe_b64encode(key[13:21]) + noise_b
        + base64.urlsafe_b64encode(key[::-1][8:16]) + noise_b)
    independent_encoded_scan = scan_region(
        independent_encoded_region, process_file="control.p0.gz", member="regions/00000_control_rw-p.bin",
        region={"start": 0, "end": len(independent_encoded_region), "perms": "rw-p", "path": ""},
        specs=[spec], fragment_index=fragments)
    fast = sorted(scan_overlapping_fragments(exact_region, fragments))
    ref = sorted(scan_overlapping_fragments_reference(exact_region, fragments))
    required_transforms = {
        "reversed_raw", "hex_lower", "hex_upper", "base64", "base64url",
        "hex_spaced", "hex_colon",
        "hex_utf16le", "hex_utf16be", "hex_utf32le", "hex_utf32be",
        "base64_utf16le", "base64_utf16be", "base64_utf32le", "base64_utf32be",
    }
    missing_transforms = sorted(required_transforms - transforms)
    result = {
        "expected_overlapping_positions": 25,
        "observed_overlapping_positions": len([p for p in overlapping_positions if 0 <= p <= 24]),
        "overlapping_positions_match_reference": fast == ref,
        "exact_full_copy_detected": len(exact_scan["exact_hits"]) == 1,
        "reversed_copy_detected": "reversed_raw" in transforms,
        "hex_copy_detected": "hex_lower" in transforms,
        "base64_copy_detected": "base64" in transforms,
        "spaced_hex_copy_detected": "hex_spaced" in transforms,
        "utf16_hex_copy_detected": "hex_utf16le" in transforms,
        "utf16_base64_copy_detected": "base64_utf16le" in transforms,
        "all_scanned_full_copy_transforms_detected": not missing_transforms,
        "missing_full_copy_transforms": missing_transforms,
        "partial_only_fragment_detected": any(
            h["key_offset"] == 9 and h["orientation"] == "forward"
            and not h["contained_in_full_raw_copy"]
            for h in partial_scan["fragment_hits"]),
        "partial_only_reversed_fragment_detected": any(
            h["key_offset"] == 9 and h["orientation"] == "reversed"
            and not h["contained_in_full_raw_copy"]
            for h in partial_scan["fragment_hits"]),
        "partial_only_encoded_fragment_detected": any(
            h.get("encoding") == "hex_lower" and h.get("encoded_offset") == 0
            and h["orientation"] == "forward" and not h["contained_in_full_copy"]
            for h in encoded_partial_scan["fragment_hits"]),
        "partial_only_reversed_encoded_fragment_detected": any(
            h.get("encoding") == "hex_lower" and h.get("encoded_offset") == 0
            and h["orientation"] == "reversed" and not h["contained_in_full_copy"]
            for h in encoded_partial_scan["fragment_hits"]),
        "partial_only_independent_base64_fragment_detected": any(
            h.get("encoding") == "base64" and h.get("encoded_basis") == "independent_raw_fragment_encoding"
            and h.get("key_offset") == 9 and h["orientation"] == "forward"
            and not h["contained_in_full_copy"]
            for h in independent_encoded_scan["fragment_hits"]),
        "partial_only_reversed_independent_base64_fragment_detected": any(
            h.get("encoding") == "base64" and h.get("encoded_basis") == "independent_raw_fragment_encoding"
            and h.get("key_offset") == 9 and h["orientation"] == "reversed"
            and not h["contained_in_full_copy"]
            for h in independent_encoded_scan["fragment_hits"]),
        "partial_only_independent_base64url_fragment_detected": any(
            h.get("encoding") == "base64url" and h.get("encoded_basis") == "independent_raw_fragment_encoding"
            and h.get("key_offset") == 13 and h["orientation"] == "forward"
            and not h["contained_in_full_copy"]
            for h in independent_encoded_scan["fragment_hits"]),
        "partial_only_reversed_independent_base64url_fragment_detected": any(
            h.get("encoding") == "base64url" and h.get("encoded_basis") == "independent_raw_fragment_encoding"
            and h.get("key_offset") == 8 and h["orientation"] == "reversed"
            and not h["contained_in_full_copy"]
            for h in independent_encoded_scan["fragment_hits"]),
    }
    result["pass"] = all([
        result["observed_overlapping_positions"] == 25,
        result["overlapping_positions_match_reference"],
        result["exact_full_copy_detected"],
        result["all_scanned_full_copy_transforms_detected"],
        result["partial_only_fragment_detected"],
        result["partial_only_reversed_fragment_detected"],
        result["partial_only_encoded_fragment_detected"],
        result["partial_only_reversed_encoded_fragment_detected"],
        result["partial_only_independent_base64_fragment_detected"],
        result["partial_only_reversed_independent_base64_fragment_detected"],
        result["partial_only_independent_base64url_fragment_detected"],
        result["partial_only_reversed_independent_base64url_fragment_detected"],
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
    fragment_index = build_extended_fragment_index(specs)
    totals = {
        "exact_hits": 0,
        "secret_exact_hits": 0,
        "transformed_hits": 0,
        "secret_transformed_hits": 0,
        "fragment_hits": 0,
        "partial_only_fragment_hits": 0,
        "encoded_fragment_hits": 0,
        "partial_only_encoded_fragment_hits": 0,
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
        "encoded_fragment_hits": 0,
        "partial_only_encoded_fragment_hits": 0,
        "partial_only_encoded_fragment_offsets": [],
        "encodings_with_fragment_hits": [],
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
                    elif rec["kind"] == "encoded_fragment":
                        totals["encoded_fragment_hits"] += 1
                        lab = per_label[rec["label"]]
                        lab["encoded_fragment_hits"] += 1
                        if rec["encoding"] not in lab["encodings_with_fragment_hits"]:
                            lab["encodings_with_fragment_hits"].append(rec["encoding"])
                        if not rec["contained_in_full_encoded_copy"]:
                            totals["partial_only_encoded_fragment_hits"] += 1
                            lab["partial_only_encoded_fragment_hits"] += 1
                            if rec["encoded_offset"] not in lab["partial_only_encoded_fragment_offsets"]:
                                lab["partial_only_encoded_fragment_offsets"].append(rec["encoded_offset"])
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
        lab["partial_only_encoded_fragment_offsets"].sort()
        lab["encodings_with_fragment_hits"].sort()
        lab["processes_with_hits"].sort()
        lab["mapping_classes_with_hits"].sort()
    wait_marker = index.get("wait_marker")
    if wait_marker and str(wait_marker).startswith("/"):
        wait_marker = "<operator-local>/" + Path(str(wait_marker)).name
    artifact_hashes = {}
    for gz in sorted(mem.glob("core.p*.gz")):
        artifact_hashes["memory/" + gz.name] = {
            "sha256": _sha256_file(gz),
            "size": gz.stat().st_size,
        }
    core_index = mem / "core_index.json"
    if core_index.exists():
        artifact_hashes["memory/core_index.json"] = {
            "sha256": _sha256_file(core_index),
            "size": core_index.stat().st_size,
        }
    return {
        # Store capture/artifact basenames and capture-relative hash paths
        # rather than operator-local absolute paths; hashes and counts identify
        # the evidence without exposing the operator's directory layout.
        "capture_dir": capture_dir.name,
        "artifact_hashes": artifact_hashes,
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


def _secret_arg_value(value: str) -> str:
    """Resolve a secret argument, supporting ``@path`` indirection.

    Direct hexadecimal/text arguments remain accepted for compatibility, but
    ``@path`` avoids placing pin/shard material in the scanner process command
    line.  The file content is stripped of surrounding whitespace only.
    """
    if value.startswith("@"):
        return Path(value[1:]).read_text(encoding="utf-8").strip()
    return value


def _target_class(label: str) -> str:
    if label.startswith("provisioning_input:"):
        return "provisioning_input"
    if label == "application_marker_component":
        return "non_secret_control"
    return "key_material"


def aggregate_captures(captures: list[dict]) -> dict:
    """Aggregate scan counters without exposing any captured byte content."""
    counter_names = [
        "exact_hits",
        "secret_exact_hits",
        "transformed_hits",
        "secret_transformed_hits",
        "fragment_hits",
        "partial_only_fragment_hits",
        "encoded_fragment_hits",
        "partial_only_encoded_fragment_hits",
        "members_scanned",
        "bytes_scanned",
    ]
    out = {
        "capture_count": len(captures),
        "captures_with_secret_exact_hits": 0,
        "captures_with_secret_transformed_hits": 0,
        "captures_with_partial_only_fragment_hits": 0,
        "captures_with_partial_only_encoded_fragment_hits": 0,
        "hit_details_truncated_captures": 0,
        "per_label": defaultdict(lambda: {
            "exact_hits": 0,
            "transformed_hits": 0,
            "fragment_hits": 0,
            "partial_only_fragment_hits": 0,
            "encoded_fragment_hits": 0,
            "partial_only_encoded_fragment_hits": 0,
        }),
        "per_target_class": defaultdict(lambda: {
            "exact_hits": 0,
            "transformed_hits": 0,
            "fragment_hits": 0,
            "partial_only_fragment_hits": 0,
            "encoded_fragment_hits": 0,
            "partial_only_encoded_fragment_hits": 0,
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
        if totals.get("partial_only_encoded_fragment_hits", 0):
            out["captures_with_partial_only_encoded_fragment_hits"] += 1
        if capture.get("hit_details_truncated"):
            out["hit_details_truncated_captures"] += 1
        for label, stats in capture.get("per_label", {}).items():
            lab = out["per_label"][label]
            cls = out["per_target_class"][_target_class(label)]
            for name in ("exact_hits", "transformed_hits", "fragment_hits",
                         "partial_only_fragment_hits", "encoded_fragment_hits",
                         "partial_only_encoded_fragment_hits"):
                count = int(stats.get(name, 0))
                lab[name] += count
                cls[name] += count
    out["per_label"] = dict(sorted(out["per_label"].items()))
    out["per_target_class"] = dict(sorted(out["per_target_class"].items()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dirs", nargs="+")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--licence-material", default="",
                    help="licence material, or @path to read it without exposing it in argv")
    ap.add_argument("--licence-token", default="",
                    help="full licence token text/JSON, or @path to read it without exposing it in argv")
    ap.add_argument("--seal-shard", default="",
                    help="hex seal shard, or @path to read it without exposing it in argv")
    ap.add_argument("--table-shard", default="",
                    help="hex table shard, or @path to read it without exposing it in argv")
    ap.add_argument("--release-pin", default="",
                    help="hex release pin, or @path to read it without exposing it in argv")
    ap.add_argument("--totp-seed", default="",
                    help="canonical base32 artifact-gate TOTP seed, or @path to read it without exposing it in argv")
    ap.add_argument("--detail-cap", type=int, default=128)
    args = ap.parse_args()
    if not HAS_NUMPY:
        raise SystemExit("numpy is required for the vectorized overlapping-fragment scan")
    artifact = Path(args.artifact).resolve()
    for attr in ("licence_material", "licence_token", "seal_shard", "table_shard", "release_pin", "totp_seed"):
        setattr(args, attr, _secret_arg_value(getattr(args, attr)))
    exp = _expected_keys(artifact, args)
    specs = _key_specs(exp)
    provisioning_labels = sorted(
        spec.label for spec in specs if spec.label.startswith("provisioning_input:"))
    scan_target_key_material = [
        "raw combined key", "root PRK", "platform purpose keys",
        "non-final HKDF-Extract intermediate PRK outputs",
    ]
    if provisioning_labels:
        scan_target_key_material.append(
            "supplied provisioning inputs (key-factor inputs in key-derivation byte forms; optional full licence token as exact/transformed token text; encoded representations covered by generic transforms)")
    results = {
        "schema": "nx-crypto-v2-memory-context-scan/v3",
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
            "additional_full_copy_representations": [
                "hex_spaced", "hex_colon",
                "hex_utf16le", "hex_utf16be", "hex_utf32le", "hex_utf32be",
                "base64_utf16le", "base64_utf16be", "base64_utf32le", "base64_utf32be",
            ],
            "unexamined_full_copy_representations": [
                "mixed-case hex", "arbitrary whitespace/punctuation wrapping",
                "chunked/MIME encodings with lines shorter than the fragment width",
                "nested/proprietary encodings", "secret-share-specific encodings",
                "compressed/encrypted copies", "lowercase/mixed-case or whitespace-grouped base32",
                "otpauth URIs and complete enrolment JSON documents",
            ],
            "unexamined_partial_representations": [
                "encoded fragments shorter than the configured widths",
                "UTF-16/UTF-32 overlapping encoded fragments",
                "independent raw-fragment encodings other than overlapping 8-byte padded base64/base64url forms",
            ],
            "scan_target_key_material": scan_target_key_material,
            "provisioning_input_use": (
                "optional licence/shard/pin arguments are used to derive expected keys; "
                "non-empty supplied values are also independent secret scan targets in the "
                "byte form used for key derivation (UTF-8 bytes for licence material; raw "
                "decoded bytes for hexadecimal shards/pin). For hexadecimal pin/shard inputs, "
                "canonical lowercase and uppercase hex text are scanned as encoded copies of "
                "those raw bytes. An optional full licence-token target scans exact/transformed "
                "copies of the supplied token text only; its overlapping JSON fragments are not "
                "treated as independent secret-fragment targets. When the token parses, canonical "
                "and compact signed-payload JSON, key_material text/decoded bytes, and signature "
                "hex/decoded bytes are additional bounded parsed-representation targets; payload "
                "and signature forms are full-copy-only. When a TOTP seed is supplied, raw decoded "
                "seed bytes and canonical/padded base32 text are additional secret targets. The "
                "six-digit runtime TOTP code is not scanned because it is too short/collision-prone."
            ),
            "provisioning_input_residue_examined": bool(provisioning_labels),
            "provisioning_input_scan_targets": provisioning_labels,
            "full_copy_only_scan_targets": sorted(
                spec.label for spec in specs
                if spec.label.startswith("provisioning_input:") and not spec.scan_fragments),
            "licence_token_parsed_representations_examined": any(
                label.startswith("provisioning_input:licence_payload_")
                or label.startswith("provisioning_input:licence_key_material_")
                or label.startswith("provisioning_input:licence_signature_")
                for label in provisioning_labels),
            "totp_seed_representations_examined": any(
                label.startswith("provisioning_input:totp_seed")
                for label in provisioning_labels),
            "totp_runtime_code_scanned": False,
            "totp_runtime_code_exclusion_reason": (
                "six-digit runtime codes are too collision-prone for meaningful "
                "exact matching in hundred-megabyte memory captures"),
            "key_schedule_or_intermediate_state_examined": bool(exp.get("intermediate_prks")),
            "key_schedule_representation_scope": (
                "non-final HKDF-Extract intermediate PRK outputs only; HMAC pad/state objects, "
                "SHA-256 compression internals, HKDF-Expand internal counters, and "
                "ChaCha/Poly1305 round/accumulator state remain unexamined"),
            "utf16_utf32_overlapping_encoded_fragments_examined": False,
            "reversed_encoded_full_copy_range_classification": False,
            "overlapping_fragment_width_bytes": 8,
            "encoded_fragment_width_bytes": dict(sorted(ENCODED_FRAGMENT_WIDTH_BYTES.items())),
            "encoded_fragment_encodings": sorted(ENCODED_FRAGMENT_WIDTH_BYTES),
            "encoded_fragment_bases": [
                "sliding windows of the canonical full-key hex/base64/base64url encodings",
                "independent padded base64/base64url encodings of overlapping 8-byte raw fragments",
            ],
            "independent_raw_fragment_base64_base64url_examined": True,
            "shorter_encoded_partial_representations_examined": False,
            "fragment_orientations": ["forward", "reversed"],
            "allocation_context": "heuristic CPython object-shape and alignment inference; not liveness proof",
            "cpython_type_address_basis": (
                "scanner-process built-in type-object addresses; on this host's non-PIE "
                "CPython executable the static built-in type addresses are stable across "
                "same-interpreter processes, but this heuristic is not portable to PIE, "
                "shared-library, other-interpreter or different-layout builds"
            ),
            "scanner_python_executable_elf_type": _elf_type(Path(sys.executable)),
            "scanner_python_version": ".".join(str(x) for x in sys.version_info[:3]),
            "capture_archive_hashes_included": True,
            "artifact_hash_paths_relative_to_capture_dir": True,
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
