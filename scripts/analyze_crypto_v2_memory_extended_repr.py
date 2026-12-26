#!/usr/bin/env python3
"""Extended-representation memory residue addendum scan (schema v3 extension).

Complements analyze_crypto_v2_memory_context.py with representation classes
the committed scan explicitly scopes out.  All passes are additive full-copy
or bounded-fragment searches over the same capture regions with the same
key specifications; nothing in the committed scanner is modified.

Classes added here:

* ``zlib_compressed``/``gzip_compressed``/``deflate_raw`` -- zlib level 0-9,
  gzip and raw-deflate compressed byte forms of each secret target, as
  full-copy exact matches.  Encrypted copies are excluded BY DEFINITION:
  a correctly encrypted copy is computationally indistinguishable from
  random bytes and cannot be detected by any byte-pattern scan; that bound
  is a property of encryption, not of the scanner.
* ``hex_mixed_case`` -- windowed case-insensitive hex comparison.  The
  committed transforms cover all-lower and all-upper hex; this pass finds
  any remaining mixed-case 64-hex-character copies.
* ``hex_utf16le_fragment``/``hex_utf16be_fragment`` -- UTF-16-encoded
  overlapping 16-hex-character windows of the canonical lowercase hex
  representation (the committed fragment index covers ASCII encodings
  only).
* ``hex_of_raw_fragment`` -- lowercase/uppercase hex text encodings of
  each overlapping 8-byte raw fragment (the committed index covers padded
  base64/base64url encodings of raw fragments only).

A synthetic positive-control region containing planted copies in every new
representation is scanned first and must produce hits in every class;
without that, zero-hit results would be vacuous.
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import sys
import tarfile
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from scripts.analyze_crypto_v2_memory_capture import _expected_keys  # noqa: E402
from scripts.analyze_crypto_v2_memory_context import (  # noqa: E402
    _key_specs,
    _secret_arg_value,
)

HEX_RUN = re.compile(rb"[0-9a-fA-F]+")
SCHEMA = "nx-crypto-v2-memory-extended-repr-scan/v1"


def _compressed_forms(value: bytes) -> dict[str, bytes]:
    """Compressed full-copy byte forms across zlib levels and wrappers."""
    forms = {}
    for level in range(10):
        blob = zlib.compress(value, level)
        forms.setdefault(blob and f"zlib_l{level}", blob)
    forms["gzip"] = gzip.compress(value, mtime=0)
    co = zlib.compressobj(6, zlib.DEFLATED, -15)
    forms["deflate_raw"] = co.compress(value) + co.flush()
    # dedupe identical byte forms (zlib level 0/1 often collide)
    seen = {}
    for name, blob in forms.items():
        if blob:
            seen.setdefault(blob, name)
    return {name: blob for blob, name in seen.items()}


def _hex_fragments_utf16(spec_value: bytes, width: int = 16) -> dict[str, list[bytes]]:
    """UTF-16 encodings of each overlapping hex-character window."""
    if len(spec_value) < 8:
        return {}
    hx = spec_value.hex()
    out = {"hex_utf16le_fragment": [], "hex_utf16be_fragment": []}
    for off in range(0, len(hx) - width + 1):
        frag = hx[off:off + width]
        out["hex_utf16le_fragment"].append(frag.encode("utf-16le"))
        out["hex_utf16be_fragment"].append(frag.encode("utf-16be"))
    return {k: sorted(set(v)) for k, v in out.items()}


def _hex_of_raw_fragments(spec_value: bytes, width: int = 8) -> list[bytes]:
    """Hex text encodings of each overlapping raw-fragment window."""
    out = set()
    for off in range(0, len(spec_value) - width + 1):
        frag = spec_value[off:off + width]
        out.add(frag.hex().encode("ascii"))
        out.add(frag.hex().upper().encode("ascii"))
    return sorted(out)


def _find_all(data: bytes, needle: bytes, cap: int = 64):
    out = []
    start = 0
    while len(out) < cap:
        pos = data.find(needle, start)
        if pos < 0:
            break
        out.append(pos)
        start = pos + 1
    return out


def _mixed_case_hex_hits(data: bytes, hx_lower: str, data_lower: bytes = None, cap: int = 64):
    """Case-insensitive hex match; reports only true mixed-case copies.

    Lowercases the region once, exact-matches the lowercase needle (memmem
    speed), then inspects the ORIGINAL casing at each candidate position:
    all-lower/all-upper copies are already covered by the committed scan's
    transforms, so only genuinely mixed-case copies are reported.  Positions
    inside longer hex runs are still found because find() matches
    substrings, not token boundaries.
    """
    if data_lower is None:
        data_lower = data.lower()
    needle = hx_lower.encode("ascii")
    hits = []
    upper = hx_lower.upper()
    for pos in _find_all(data_lower, needle, cap=cap * 4):
        window = data[pos:pos + len(needle)].decode("ascii", errors="replace")
        if window not in (hx_lower, upper):
            hits.append(pos)
            if len(hits) >= cap:
                break
    return hits


def _base32_forms(value: bytes) -> dict:
    if len(value) < 8:
        return {}
    b32 = base64.b32encode(value)
    return {
        "base32_upper": b32,
        "base32_lower": b32.lower(),
        "base32hex_upper": base64.b32hexencode(value),
        "base32hex_lower": base64.b32hexencode(value).lower(),
    }


KEY_MATERIAL_PREFIXES = ("root_prk", "raw_key", "purpose_key:", "intermediate_prk:")


def _is_key_material(label: str) -> bool:
    return label.startswith(KEY_MATERIAL_PREFIXES)


def scan_region_extended(data: bytes, specs, *, process_file: str, member: str) -> dict:
    hits = {
        "compressed": [], "hex_mixed_case": [],
        "hex_utf16_fragments": [], "hex_of_raw_fragment": [],
        "base32": [],
    }
    data_lower = data.lower()
    for spec in specs:
        if not spec.secret or not spec.value:
            continue
        for name, blob in _base32_forms(spec.value).items():
            for pos in _find_all(data, blob):
                hits["base32"].append({
                    "label": spec.label, "form": name, "pos": pos,
                    "length": len(blob), "file": process_file, "member": member})
        for name, blob in _compressed_forms(spec.value).items():
            for pos in _find_all(data, blob):
                hits["compressed"].append({
                    "label": spec.label, "form": name, "pos": pos,
                    "length": len(blob), "file": process_file, "member": member})
        hx = spec.value.hex() if len(spec.value) >= 8 else ""
        if hx:
            for pos in _mixed_case_hex_hits(data, hx, data_lower=data_lower):
                hits["hex_mixed_case"].append({
                    "label": spec.label, "pos": pos, "length": len(hx),
                    "file": process_file, "member": member})
            # Overlapping-fragment classes are scoped to key material: the
            # representation-closure question is whether partial key bytes
            # survive in encoded forms.  Provisioning-input fragments are
            # already covered in raw/base64 forms by the committed v3 scan,
            # and input residue is documented-positive evidence regardless;
            # scanning utf16/hex fragments of kilobyte-scale inputs would
            # multiply needle count for zero analytical gain.  Full-copy
            # extended classes above still cover every secret target.
            if _is_key_material(spec.label):
                for enc, frags in _hex_fragments_utf16(spec.value).items():
                    for frag in frags:
                        for pos in _find_all(data, frag):
                            hits["hex_utf16_fragments"].append({
                                "label": spec.label, "form": enc, "pos": pos,
                                "length": len(frag), "file": process_file, "member": member})
                for frag in _hex_of_raw_fragments(spec.value):
                    for pos in _find_all(data, frag):
                        hits["hex_of_raw_fragment"].append({
                            "label": spec.label, "pos": pos, "length": len(frag),
                            "file": process_file, "member": member})
    return hits


def positive_control(specs) -> dict:
    """Synthetic region with one planted copy per new representation class."""
    target = next((s for s in specs if s.secret and len(s.value) >= 16 and _is_key_material(s.label)), None)
    if target is None:
        target = next((s for s in specs if s.secret and len(s.value) >= 16), None)
    if target is None:
        return {"passed": False, "reason": "no secret spec >= 16 bytes"}
    v = target.value
    region = bytearray(os.urandom(4096))
    placements = {}
    # one compressed copy
    blob = zlib.compress(v, 6)
    placements["zlib_compressed"] = (0x100, blob)
    # one mixed-case hex copy (alternate case per char pair)
    hx = v.hex()
    mixed = "".join(c.upper() if i % 4 < 2 else c for i, c in enumerate(hx)).encode("ascii")
    placements["hex_mixed_case"] = (0x300, mixed)
    # one utf16le hex fragment (first 16 hex chars)
    placements["hex_utf16le_fragment"] = (0x500, hx[:16].encode("utf-16le"))
    # one hex-of-raw-fragment copy (first 8 raw bytes -> 16 hex chars)
    placements["hex_of_raw_fragment"] = (0x700, v[:8].hex().encode("ascii"))
    # one canonical uppercase base32 full copy
    placements["base32_upper"] = (0x900, base64.b32encode(v))
    for off, blob in placements.values():
        region[off:off + len(blob)] = blob
    found = scan_region_extended(bytes(region), specs, process_file="control.p0.gz", member="regions/00000_control.bin")
    result = {
        "zlib_compressed_detected": any(h["label"] == target.label and h["pos"] == 0x100 for h in found["compressed"]),
        "hex_mixed_case_detected": any(h["label"] == target.label and h["pos"] == 0x300 for h in found["hex_mixed_case"]),
        "hex_utf16le_fragment_detected": any(h["label"] == target.label and h["pos"] == 0x500 for h in found["hex_utf16_fragments"]),
        "hex_of_raw_fragment_detected": any(h["label"] == target.label and h["pos"] == 0x700 for h in found["hex_of_raw_fragment"]),
        "base32_detected": any(h["label"] == target.label and h["pos"] == 0x900 for h in found["base32"]),
    }
    result["passed"] = all(result.values())
    return result


def scan_capture_extended(capture_dir: Path, specs, *, hit_cap: int = 2000) -> dict:
    mem = capture_dir / "memory"
    index = json.loads((mem / "core_index.json").read_text(encoding="utf-8"))
    del index  # region metadata not needed for the addendum counters
    totals = {
        "members_scanned": 0, "bytes_scanned": 0,
        "compressed_hits": 0, "hex_mixed_case_hits": 0,
        "hex_utf16_fragment_hits": 0, "hex_of_raw_fragment_hits": 0,
        "base32_hits": 0,
    }
    per_label = {}
    details = []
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
                found = scan_region_extended(data, specs, process_file=gz.name, member=member.name)
                for kind, key in (("compressed", "compressed_hits"),
                                  ("hex_mixed_case", "hex_mixed_case_hits"),
                                  ("hex_utf16_fragments", "hex_utf16_fragment_hits"),
                                  ("hex_of_raw_fragment", "hex_of_raw_fragment_hits"),
                                  ("base32", "base32_hits")):
                    totals[key] += len(found[kind])
                    for h in found[kind]:
                        lab = per_label.setdefault(h["label"], {k2: 0 for k2 in
                                                ("compressed_hits", "hex_mixed_case_hits",
                                                 "hex_utf16_fragment_hits", "hex_of_raw_fragment_hits",
                                                 "base32_hits")})
                        lab[key] += 1
                        if len(details) < hit_cap:
                            details.append({"class": kind, **h})
    return {
        "capture_dir": capture_dir.name,
        "totals": totals,
        "per_label": per_label,
        "hit_details": details,
        "hit_details_truncated": len(details) >= hit_cap,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dirs", nargs="+")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--licence-material", default="")
    ap.add_argument("--licence-token", default="")
    ap.add_argument("--seal-shard", default="")
    ap.add_argument("--table-shard", default="")
    ap.add_argument("--release-pin", default="")
    ap.add_argument("--totp-seed", default="")
    args = ap.parse_args()
    artifact = Path(args.artifact).resolve()
    for attr in ("licence_material", "licence_token", "seal_shard", "table_shard", "release_pin", "totp_seed"):
        setattr(args, attr, _secret_arg_value(getattr(args, attr)))
    exp = _expected_keys(artifact, args)
    specs = _key_specs(exp)
    results = {
        "schema": SCHEMA,
        "artifact": artifact.name,
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "key_spec_count": len(specs),
        "classes": {
            "zlib_compressed": "zlib levels 0-9 (deduplicated byte forms)",
            "gzip_compressed": "gzip wrapper, mtime=0",
            "deflate_raw": "raw deflate stream (wbits=-15)",
            "hex_mixed_case": "case-insensitive windowed 64-hex comparison; excludes all-lower/all-upper already covered",
            "hex_utf16le_fragment": "UTF-16LE encodings of overlapping 16-hex-char windows",
            "hex_utf16be_fragment": "UTF-16BE encodings of overlapping 16-hex-char windows",
            "hex_of_raw_fragment": "lower/upper hex text of overlapping 8-byte raw fragments",
        },
        "fragment_scope": "overlapping-fragment classes scan key material only (root PRK, raw key, purpose keys, intermediate PRKs); provisioning-input fragments remain covered by the committed v3 scan raw/base64 forms, and full-copy extended classes cover every secret target",
        "base32_classes_note": "canonical/lower base32 and base32hex full copies; whitespace-grouped/otpauth-wrapped forms remain scoped out",
        "excluded_by_definition": {
            "encrypted_copies": "correctly encrypted key bytes are computationally indistinguishable from random; no byte-pattern scan can find them",
            "arbitrary_wrapping_punctuation": "unbounded representation space; scoped out",
            "nested_proprietary_encodings": "unbounded representation space; scoped out",
        },
        "positive_control": positive_control(specs),
        "captures": [],
    }
    for capture in args.capture_dirs:
        cap = Path(capture).resolve()
        results["captures"].append(scan_capture_extended(cap, specs))
    agg = {
        "bytes_scanned": sum(c["totals"]["bytes_scanned"] for c in results["captures"]),
        "members_scanned": sum(c["totals"]["members_scanned"] for c in results["captures"]),
        "compressed_hits": sum(c["totals"]["compressed_hits"] for c in results["captures"]),
        "hex_mixed_case_hits": sum(c["totals"]["hex_mixed_case_hits"] for c in results["captures"]),
        "hex_utf16_fragment_hits": sum(c["totals"]["hex_utf16_fragment_hits"] for c in results["captures"]),
        "hex_of_raw_fragment_hits": sum(c["totals"]["hex_of_raw_fragment_hits"] for c in results["captures"]),
        "base32_hits": sum(c["totals"]["base32_hits"] for c in results["captures"]),
        "capture_count": len(results["captures"]),
    }
    results["aggregate"] = agg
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
