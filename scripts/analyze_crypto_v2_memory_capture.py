#!/usr/bin/env python3
"""Analyze nx-crypto-v2 freeze captures for expected key material.

Derives the expected raw key/root PRK/purpose key from the artifact's own
embedded shares + split-bootstrap fragments (and optional external runtime
factors) and scans captured memory archives for exact byte patterns.  Counts
and booleans are reported; raw keys and raw capture bytes are never printed.

This is a bounded memcmp scan (not a semantic/statistical scan): absence of a
32-byte pattern at a capture point does not prove zero residue at other times.
"""
from __future__ import annotations

import argparse
import ast
import base64
import gzip
import hashlib
import json
import tarfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.core import crypto_profile_v2 as c  # noqa: E402
from obfuscator.key_emit import combine_shares  # noqa: E402
from obfuscator.split_bootstrap import recover_bootstrap_key  # noqa: E402


def _literals(src: str) -> dict:
    wanted = {
        "_BLOB_S0", "_BLOB_S1", "_NX_BUILD_ID", "_NX_CRYPTO_PROFILE",
        "_NX_CRYPTO_CONTEXTS", "_NX_CUSTOMER_SALT", "_NX_LICENCE_BOUND",
        "_NX_OPERATOR_BOUND", "_NX_PIN_BOUND", "_NX_SB_HEAD",
        "_NX_SB_TRAIL", "_NX_SB_THIRD", "_NX_SPLIT_BOOTSTRAP",
        "_NX_SPLIT_BOOTSTRAP_ARMED", "_NX_CRYPTO_ENVELOPE_VERSION",
    }
    out = {}
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in wanted:
                try:
                    out[target.id] = ast.literal_eval(node.value)
                except Exception:
                    pass
    return out


def _expected_keys(artifact: Path, args) -> dict:
    src = artifact.read_text(encoding="utf-8")
    vals = _literals(src)
    raw_share = combine_shares(vals["_BLOB_S0"], vals["_BLOB_S1"])
    split_armed = bool(vals.get("_NX_SPLIT_BOOTSTRAP_ARMED")
                       or vals.get("_NX_SPLIT_BOOTSTRAP"))
    fragments = [vals.get(k) for k in
                 ("_NX_SB_HEAD", "_NX_SB_TRAIL", "_NX_SB_THIRD")]
    fragments = [f for f in fragments if isinstance(f, str)]
    if split_armed and len(fragments) >= 2:
        mask_r = recover_bootstrap_key(fragments, 2)
        raw_key = bytes(a ^ b for a, b in zip(raw_share, mask_r))
    else:
        raw_key = raw_share
    # Secret factors for a bound build (this example is unbound; optional
    # args still let the script analyze bound captures).
    licence_material = (args.licence_material or "").encode("utf-8")
    licence_token = (getattr(args, "licence_token", "") or "").encode("utf-8")
    seal_shard_raw = bytes.fromhex(args.seal_shard) if args.seal_shard else b""
    table_shard_raw = bytes.fromhex(args.table_shard) if args.table_shard else b""
    seal_shard = seal_shard_raw.hex().encode("ascii") if seal_shard_raw else b""
    table_shard = table_shard_raw.hex().encode("ascii") if table_shard_raw else b""
    release_pin = (bytes.fromhex(args.release_pin)
                   if args.release_pin else b"")
    root = c.root_prk(
        raw_key, str(vals.get("_NX_BUILD_ID", "")),
        licence_material=licence_material, seal_shard=seal_shard,
        table_shard=table_shard, release_pin=release_pin)
    purpose_keys = {}
    contexts = vals.get("_NX_CRYPTO_CONTEXTS") or {}
    for plat, ctx in contexts.items():
        purpose_keys[plat] = c.derive_purpose_key(
            root, c.PURPOSE_NATIVE_PAYLOAD, ctx)
    return {
        "values": vals,
        "raw_key": raw_key,
        "root_prk": root,
        "purpose_keys": purpose_keys,
        "split_bootstrap": split_armed,
        "provisioning_inputs": {
            "licence_material": licence_material,
            "licence_token_json": licence_token,
            "seal_shard": seal_shard_raw,
            "table_shard": table_shard_raw,
            "release_pin": release_pin,
        },
    }


def _fragments(raw: bytes, width: int = 8):
    """Non-overlapping fixed-width fragments for partial-residue scanning."""
    if not raw:
        return []
    return [raw[i:i + width] for i in range(0, len(raw), width)
            if len(raw[i:i + width]) == width]


def _scan_archives(memdir: Path, needles: dict) -> dict:
    summary = {
        "needles": {},
        "partial_fragments": {},
        "files": sorted(p.name for p in memdir.glob("core.p*.gz")),
        "scan_scope": {
            "exact_bytes": True,
            "partial_fragment_width_bytes": 8,
            "partial_fragment_basis": "non-overlapping 8-byte chunks of expected key material",
            "mapping_context": "per-member perms captured; file-backed vs anonymous path mapping not individually resolved",
            "allocator_context": "not classified; freed/allocator-retained fragments not separately identifiable",
        },
    }
    for label in needles:
        summary["needles"][label] = {
            "raw_bytes_hits": 0,
            "hex_or_base64_hits": 0,
            "member_hits": 0,
            "anonymous_rw_members": 0,
            "processes_with_hits": [],
        }
        summary["partial_fragments"][label] = {
            "fragment_hits": 0,
            "fragment_member_hits": 0,
            "fragments_with_hits": 0,
            "processes_with_hits": [],
        }
    partial_by_label = {
        label: _fragments(b"".join(info.get("raw", [])))
        for label, info in needles.items()
    }
    for gz in sorted(memdir.glob("core.p*.gz")):
        with gzip.open(gz, "rb") as fh, tarfile.open(
                fileobj=fh, mode="r|") as tar:
            for member in tar:
                if not member.isfile() or not member.name.startswith("regions/"):
                    continue
                data = tar.extractfile(member).read()
                if not data:
                    continue
                perms = member.name.rsplit("_", 1)[-1].replace(".bin", "")
                for label, info in needles.items():
                    hits = 0
                    for needle in info["raw"]:
                        if not needle:
                            continue
                        start = 0
                        while True:
                            pos = data.find(needle, start)
                            if pos < 0:
                                break
                            hits += 1
                            start = pos + 1
                            if hits > 64:
                                break
                    if hits:
                        rec = summary["needles"][label]
                        rec["raw_bytes_hits"] += hits
                        rec["member_hits"] += 1
                        if perms.strip() == "rw-p" or perms.strip().startswith("rw-p"):
                            rec["anonymous_rw_members"] += 1
                        if gz.name not in rec["processes_with_hits"]:
                            rec["processes_with_hits"].append(gz.name)
                    for pat in info.get("text", []):
                        if pat and pat in data:
                            rec = summary["needles"][label]
                            rec["member_hits"] += 1
                            rec["hex_or_base64_hits"] += 1
                            if gz.name not in rec["processes_with_hits"]:
                                rec["processes_with_hits"].append(gz.name)
                    # Partial-fragment scan (8-byte chunks), separate from exact match.
                    frag_hits = 0
                    frag_indices = set()
                    for idx, frag in enumerate(partial_by_label.get(label, [])):
                        pos = data.find(frag)
                        if pos >= 0:
                            frag_hits += 1
                            frag_indices.add(idx)
                    if frag_hits:
                        prec = summary["partial_fragments"][label]
                        prec["fragment_hits"] += frag_hits
                        prec["fragment_member_hits"] += 1
                        prec["fragments_with_hits"] += len(frag_indices)
                        if gz.name not in prec["processes_with_hits"]:
                            prec["processes_with_hits"].append(gz.name)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dirs", nargs="+")
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--licence-material", default="")
    ap.add_argument("--seal-shard", default="")
    ap.add_argument("--table-shard", default="")
    ap.add_argument("--release-pin", default="")
    args = ap.parse_args()
    artifact = Path(args.artifact).resolve()
    exp = _expected_keys(artifact, args)
    marker = b"V2_CAPTURE_PAYLOAD_RUNNING"
    needles = {
        "root_prk": {
            "raw": [exp["root_prk"]],
            "text": [exp["root_prk"].hex().encode(),
                     base64.b64encode(exp["root_prk"])],
        },
        "raw_key": {
            "raw": [exp["raw_key"]],
            "text": [exp["raw_key"].hex().encode(),
                     base64.b64encode(exp["raw_key"])],
        },
        "purpose_keys": {
            "raw": list(exp["purpose_keys"].values()),
            "text": [],
        },
        "application_marker_component": {
            "raw": [],
            "text": [marker],
        },
        "build_id_text": {
            "raw": [],
            "text": [str(exp["values"].get("_NX_BUILD_ID", "")).encode()],
        },
    }
    results = {
        "schema": "nx-crypto-v2-memory-forensics/v1",
        "artifact": str(artifact),
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "artifact_profile": exp["values"].get("_NX_CRYPTO_PROFILE"),
        "artifact_split_bootstrap": exp["split_bootstrap"],
        "purpose_key_count": len(exp["purpose_keys"]),
        "method": (
            "bounded exact-byte memcmp scan over gzipped region dumps; "
            "counts/booleans only, raw keys/capture bytes not published"),
        "captures": [],
    }
    for d in args.capture_dirs:
        cap = Path(d).resolve()
        mem = cap / "memory"
        idx = json.loads((mem / "core_index.json").read_text(encoding="utf-8"))
        scan = _scan_archives(mem, needles)
        rec = {
            "capture_dir": str(cap),
            "launch_to_capture_s": idx.get("launch_to_capture_s"),
            "delay_arg": idx.get("delay_arg"),
            "wait_marker": idx.get("wait_marker"),
            "post_marker_delay": idx.get("post_marker_delay"),
            "frozen_processes": len(idx.get("frozen_pids", [])),
            "regions_total": sum(len(p.get("regions", []))
                                 for p in idx.get("processes", [])),
            "dumped_bytes_total": sum(p.get("dumped_total", 0)
                                      for p in idx.get("processes", [])),
            "scan": scan,
        }
        results["captures"].append(rec)
    text = json.dumps(results, indent=2, sort_keys=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
