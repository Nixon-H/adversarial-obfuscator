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


def _licence_token_scan_inputs(token_text: str, licence_material: bytes) -> tuple[dict, dict, dict]:
    """Derive bounded parsed licence-token scan representations.

    Returns ``(inputs, scan_fragments, secret)`` maps keyed by provisioning-input
    name.  Payload JSON forms are full-copy-only targets because their small
    overlapping windows are structural text.  Signature components are token
    residue but are not key material, so they are non-secret full-copy-only
    targets.  ``key_material`` remains secret and is scanned both as the text
    form used by the loader and, when valid hex, as decoded raw bytes.
    """
    inputs = {}
    scan_fragments = {}
    secret = {}
    if not token_text:
        return inputs, scan_fragments, secret
    try:
        document = json.loads(token_text)
    except (TypeError, ValueError):
        return inputs, scan_fragments, secret
    if not isinstance(document, dict):
        return inputs, scan_fragments, secret
    payload = document.get("payload")
    if isinstance(payload, dict) and payload:
        canonical_bytes = json.dumps(
            payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        compact_bytes = json.dumps(
            payload, separators=(",", ":")).encode("utf-8")
        inputs["licence_payload_canonical_json"] = canonical_bytes
        scan_fragments["licence_payload_canonical_json"] = False
        secret["licence_payload_canonical_json"] = True
        if compact_bytes != canonical_bytes:
            inputs["licence_payload_compact_json"] = compact_bytes
            scan_fragments["licence_payload_compact_json"] = False
            secret["licence_payload_compact_json"] = True
        key_material = payload.get("key_material")
        if isinstance(key_material, str) and key_material:
            key_text = key_material.encode("utf-8")
            # The independently supplied licence-material target is already the
            # exact byte form used in key derivation in the production spot
            # check.  Add the parsed field separately only when it differs, so
            # identical input does not double-count one representation.
            if key_text != licence_material:
                inputs["licence_key_material_text"] = key_text
                scan_fragments["licence_key_material_text"] = True
                secret["licence_key_material_text"] = True
            try:
                key_raw = bytes.fromhex(key_material)
            except ValueError:
                key_raw = b""
            if key_raw:
                inputs["licence_key_material_raw"] = key_raw
                scan_fragments["licence_key_material_raw"] = True
                secret["licence_key_material_raw"] = True
    signature = document.get("sig")
    if isinstance(signature, str) and signature:
        inputs["licence_signature_hex"] = signature.encode("utf-8")
        scan_fragments["licence_signature_hex"] = False
        secret["licence_signature_hex"] = False
        try:
            signature_raw = bytes.fromhex(signature)
        except ValueError:
            signature_raw = b""
        if signature_raw:
            inputs["licence_signature_raw"] = signature_raw
            scan_fragments["licence_signature_raw"] = False
            secret["licence_signature_raw"] = False
    return inputs, scan_fragments, secret


def _totp_seed_scan_inputs(seed_text: str) -> tuple[dict, dict, dict]:
    """Derive scan representations for an artifact-local TOTP seed.

    The emitted gate reconstructs raw seed bytes at runtime.  Base32 text is
    build/enrolment material rather than a runtime input, but scanning it is a
    useful leakage control.  The six-digit runtime code is deliberately not a
    scan target: at six digits it is too collision-prone to mean anything in a
    hundred-megabyte memory capture.
    """
    inputs = {}
    scan_fragments = {}
    secret = {}
    if not seed_text:
        return inputs, scan_fragments, secret
    from obfuscator.totp import normalize_base32_secret
    from obfuscator.totp_gate import canonical_seed, seed_bytes
    raw = seed_bytes(seed_text)
    canonical = canonical_seed(seed_text)
    padded = normalize_base32_secret(seed_text)
    inputs["totp_seed_raw"] = raw
    scan_fragments["totp_seed_raw"] = True
    secret["totp_seed_raw"] = True
    inputs["totp_seed_base32"] = canonical.encode("ascii")
    scan_fragments["totp_seed_base32"] = True
    secret["totp_seed_base32"] = True
    if padded != canonical:
        inputs["totp_seed_base32_padded"] = padded.encode("ascii")
        scan_fragments["totp_seed_base32_padded"] = True
        secret["totp_seed_base32_padded"] = True
    return inputs, scan_fragments, secret


def _root_prk_schedule(raw_key: bytes, build_id: str, *, licence_material: bytes,
                       seal_shard: bytes, table_shard: bytes,
                       release_pin: bytes) -> dict[str, bytes]:
    """Derive the bounded non-final HKDF-Extract intermediate PRK chain.

    The final extraction output is already scanned as ``root_prk``.  These are
    the four preceding PRK outputs in the fixed production chain.  HMAC pad
    bytes, SHA-256 compression internals and ChaCha/Poly1305 state are outside
    this bounded representation set.
    """
    salt_material = (b"nx-crypto-v2|root-salt|v1\x00"
                     + str(build_id).encode("utf-8"))
    salt = hashlib.sha256(salt_material).digest()
    prk = c.hkdf_extract(salt, raw_key)
    stages = {"initial_extract": prk}
    names = {
        "licence": "after_licence",
        "operator-seal": "after_operator_seal",
        "operator-table": "after_operator_table",
    }
    for label, value in (
            ("licence", licence_material),
            ("operator-seal", seal_shard),
            ("operator-table", table_shard),
            ("release-pin", release_pin)):
        framed = (len(label.encode("ascii")).to_bytes(2, "big")
                  + label.encode("ascii")
                  + len(bytes(value)).to_bytes(4, "big") + bytes(value))
        prk = c.hkdf_extract(prk, framed)
        if label in names:
            stages[names[label]] = prk
    expected_final = c.root_prk(
        raw_key, build_id, licence_material=licence_material,
        seal_shard=seal_shard, table_shard=table_shard,
        release_pin=release_pin)
    if prk != expected_final:
        raise RuntimeError("key-schedule derivation diverged from root_prk")
    return stages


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
    intermediate_prks = _root_prk_schedule(
        raw_key, str(vals.get("_NX_BUILD_ID", "")),
        licence_material=licence_material, seal_shard=seal_shard,
        table_shard=table_shard, release_pin=release_pin)
    provisioning_inputs = {
        "licence_material": licence_material,
        "licence_token_json": licence_token,
        "seal_shard": seal_shard_raw,
        "table_shard": table_shard_raw,
        "release_pin": release_pin,
    }
    provisioning_scan_fragments = {}
    provisioning_secret = {}
    for source in (
            _licence_token_scan_inputs(
                getattr(args, "licence_token", "") or "", licence_material),
            _totp_seed_scan_inputs(getattr(args, "totp_seed", "") or "")):
        extra_inputs, extra_fragments, extra_secret = source
        provisioning_inputs.update(extra_inputs)
        provisioning_scan_fragments.update(extra_fragments)
        provisioning_secret.update(extra_secret)
    return {
        "values": vals,
        "raw_key": raw_key,
        "root_prk": root,
        "purpose_keys": purpose_keys,
        "intermediate_prks": intermediate_prks,
        "split_bootstrap": split_armed,
        "provisioning_inputs": provisioning_inputs,
        "provisioning_input_scan_fragments": provisioning_scan_fragments,
        "provisioning_input_secret": provisioning_secret,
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
