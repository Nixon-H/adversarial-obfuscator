#!/usr/bin/env python3
"""Key-schedule-state and derived-material memory scan for v2 captures.

Closes the remaining enumerated representation classes for the seven
TOTP-enabled production captures: decryption-equivalent derived material
(ChaCha20 keystream, the Poly1305 one-time key, and the initial
counter/nonce state block that embeds the key verbatim), artifact-local
TOTP gate intermediates (HMAC-SHA1 HOTP digests for the counters in
effect at capture time), and provisioning-input fragments in the extended
classes (UTF-16 encodings and hex-of-raw windows) that the earlier
extended-representation scan scoped to key material only.

All keystream needles are recomputed from the artifact's embedded NXAE v2
envelope: the purpose key is derived through the same HKDF schedule the
loader uses, and correctness is proven by verifying the envelope's
Poly1305 tag before scanning.  If the tag does not verify for any
derived context key the script aborts — without that, zero-hit results
would be vacuous.
"""
import argparse
import base64
import gzip
import hashlib
import hmac as hmac_mod
import json
import os
import re
import struct
import sys
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from obfuscator.chacha20 import chacha20_block  # noqa: E402
from obfuscator.core import crypto_profile_v2 as c  # noqa: E402
from obfuscator.totp_gate import seed_bytes as totp_seed_bytes  # noqa: E402
from scripts.analyze_crypto_v2_memory_capture import (  # noqa: E402
    _expected_keys,
)
from scripts.analyze_crypto_v2_memory_context import (  # noqa: E402
    _secret_arg_value,
)

SCHEMA = "nx-crypto-v2-memory-keystream-state-scan/v1"
_BIG_B64 = re.compile(rb'["\']([A-Za-z0-9+/=]{400,})["\']')

# Scan needle budgets.  The keystream scan samples blocks at a fixed
# stride plus full first blocks and dense 16-byte fragments of the first
# few blocks; a contiguous surviving keystream buffer registers at the
# sampled positions and partial survival registers through fragments.
_BLOCK_STRIDE = 32
_HEAD_BLOCKS = 8
_FRAG_BLOCKS = 4
_FRAG_WIDTH = 16
_TOTP_WINDOW_STEPS = 4


def _extract_envelope(artifact: Path) -> bytes:
    data = artifact.read_bytes()
    best = None
    for m in _BIG_B64.finditer(data):
        try:
            blob = base64.b64decode(m.group(1))
        except ValueError:
            continue
        if blob[:4] == b"NXAE":
            best = blob
    if best is None:
        raise SystemExit("no embedded NXAE envelope found in artifact")
    return best


def _payload_key(artifact: Path, args) -> tuple[bytes, bytes, dict]:
    """Derive the envelope purpose key; prove it via the Poly1305 tag."""
    envelope = _extract_envelope(artifact)
    parsed = c.parse_envelope(bytes(envelope))
    exp = _expected_keys(artifact, args)
    candidates = {}
    for platform, key in exp.get("purpose_keys", {}).items():
        candidates[str(platform)] = bytes(key)
    for platform, key in candidates.items():
        try:
            c.open_envelope_with_key(key, bytes(envelope),
                                     parsed["context"] or None)
            return key, parsed["nonce"], {"platform": platform,
                                          "envelope": parsed,
                                          "expected": exp}
        except (ValueError, Exception):
            continue
    raise SystemExit("no derived purpose key verifies the embedded "
                     "envelope — needle derivation unproven")


def _keystream_needles(key: bytes, nonce: bytes, ct_len: int,
                       ciphertext: bytes = b""):
    nblocks = (ct_len + 63) // 64
    needles = {
        "chacha20_state_block": [],
        "poly1305_otk": [],
        "keystream_head": [],
        "keystream_block_sampled": [],
        "keystream_fragment_16b": [],
    }
    constant = b"expand 32-byte k"
    for counter in range(0, _FRAG_BLOCKS + 1):
        state = (constant + key
                 + struct.pack("<I", counter) + nonce)
        needles["chacha20_state_block"].append(
            {"form": f"state_ctr{counter}", "needle": state})
    block0 = chacha20_block(key, 0, nonce)
    needles["poly1305_otk"].append(
        {"form": "poly1305_one_time_key", "needle": block0[:32]})
    head = b"".join(
        chacha20_block(key, ctr, nonce) for ctr in range(1, _HEAD_BLOCKS + 1))
    needles["keystream_head"].append(
        {"form": f"blocks_1_{_HEAD_BLOCKS}", "needle": head})
    for ctr in range(1, nblocks + 1, _BLOCK_STRIDE):
        needles["keystream_block_sampled"].append(
            {"form": f"block_{ctr}", "needle": chacha20_block(key, ctr, nonce)})
    frag_src = b"".join(
        chacha20_block(key, ctr, nonce) for ctr in range(1, _FRAG_BLOCKS + 1))
    seen = set()
    for off in range(0, len(frag_src) - _FRAG_WIDTH + 1):
        frag = frag_src[off:off + _FRAG_WIDTH]
        if frag in seen:
            continue
        seen.add(frag)
        needles["keystream_fragment_16b"].append(
            {"form": f"frag_off{off}", "needle": frag})
    # Wherever the plaintext is all zeros the ciphertext equals the
    # keystream (ct = pt XOR ks), so a keystream-pattern match there is
    # indistinguishable from a copy of the envelope's own ciphertext —
    # which legitimately resides in memory.  Drop such needles; hits on
    # the remainder can only be genuine derived-material residue.  The
    # block-0 one-time key can never coincide (counter 0 is not XORed).
    meta = {"ciphertext_coincident_excluded": 0}
    if ciphertext:
        for group in ("keystream_block_sampled", "keystream_fragment_16b",
                      "keystream_head"):
            kept = [n for n in needles[group] if n["needle"] not in ciphertext]
            meta["ciphertext_coincident_excluded"] += len(needles[group]) - len(kept)
            needles[group] = kept
    return needles, meta


def _hotp_needles(seed_text: str, capture_epochs: list) -> list:
    seed = totp_seed_bytes(seed_text.strip())
    counters = set()
    for epoch in capture_epochs:
        center = int(epoch) // 30
        for step in range(-_TOTP_WINDOW_STEPS, _TOTP_WINDOW_STEPS + 1):
            ctr = center + step
            if ctr >= 0:
                counters.add(ctr)
    out = []
    for ctr in sorted(counters):
        digest = hmac_mod.new(seed, struct.pack(">Q", ctr),
                              hashlib.sha1).digest()
        out.append({"form": f"hotp_counter_{ctr}", "needle": digest,
                    "counter": ctr})
    return out


def _utf16_frags(text: bytes, width: int = 16):
    out = {"utf16le": [], "utf16be": []}
    for off in range(0, len(text) - width + 1):
        frag = text[off:off + width]
        out["utf16le"].append(frag.decode("ascii").encode("utf-16le"))
        out["utf16be"].append(frag.decode("ascii").encode("utf-16be"))
    return {k: sorted(set(v)) for k, v in out.items()}


def _hex_of_raw_frags(raw: bytes, width: int = 8):
    out = set()
    for off in range(0, len(raw) - width + 1):
        frag = raw[off:off + width]
        out.add(frag.hex().encode("ascii"))
        out.add(frag.hex().upper().encode("ascii"))
    return sorted(out)


def _provisioning_needles(exp: dict, cap: int = 1024):
    """Extended-fragment needles for small secret provisioning inputs.

    Scoped to inputs whose canonical memory form is <= ``cap`` bytes:
    the security-relevant pins/shards/seed/licence-material fields.
    Multi-kilobyte structural JSON is excluded as before — its
    overlapping windows are structural text, not residue semantics.
    """
    out = {}
    inputs = exp.get("provisioning_inputs", {})
    secret_flags = exp.get("provisioning_input_secret", {})
    for name, value in sorted(inputs.items()):
        if not value or len(value) > cap:
            continue
        if not secret_flags.get(name, True):
            continue
        if name in ("licence_payload_canonical_json",
                    "licence_payload_compact_json",
                    "licence_token_json"):
            continue
        needles = []
        raw = bytes(value)
        # hex text form (the stored runtime form for pin/shard)
        try:
            decoded = bytes.fromhex(raw.decode("ascii"))
            hex_text = raw
        except (ValueError, UnicodeDecodeError):
            decoded = b""
            hex_text = raw.hex().encode("ascii") if len(raw) >= 8 else b""
        if hex_text and len(hex_text) >= 16:
            for enc, frags in _utf16_frags(hex_text).items():
                for frag in frags:
                    needles.append({"form": f"hextext_{enc}", "needle": frag})
        base = decoded or raw
        if len(base) >= 8:
            for frag in _hex_of_raw_frags(base):
                needles.append({"form": "hex_of_raw_frag", "needle": frag})
            if all(b < 128 for b in raw[:cap]):
                for enc, frags in _utf16_frags(raw[:cap]).items():
                    for frag in frags:
                        needles.append({"form": f"rawtext_{enc}", "needle": frag})
        if needles:
            out[f"provisioning_input:{name}"] = needles
    return out


def _find_all(data: bytes, needle: bytes, cap: int = 16):
    out = []
    start = 0
    while len(out) < cap:
        pos = data.find(needle, start)
        if pos < 0:
            break
        out.append(pos)
        start = pos + 1
    return out


def _positive_control(needle_groups: dict) -> dict:
    region = bytearray(os.urandom(8192))
    placements = []
    off = 0x100
    for group, needles in sorted(needle_groups.items()):
        if not needles:
            continue
        needle = needles[0]["needle"]
        region[off:off + len(needle)] = needle
        placements.append({"class": group, "pos": off, "needle": needle})
        off += 0x200
    misses = []
    for p in placements:
        found = _find_all(bytes(region), p["needle"])
        if p["pos"] not in found:
            misses.append(p["class"])
    return {"passed": not misses and bool(placements),
            "classes_checked": len(placements), "misses": misses}


def _capture_epoch(capture_dir: Path) -> float:
    idx = capture_dir / "memory" / "core_index.json"
    meta = json.loads(idx.read_text(encoding="utf-8"))
    launch_delay = float(meta.get("launch_to_capture_s") or 0.0)
    return idx.stat().st_mtime - launch_delay


def _scan_capture(capture_dir: Path, groups: dict, hit_cap: int = 4000) -> dict:
    mem = capture_dir / "memory"
    totals = {"members_scanned": 0, "bytes_scanned": 0}
    for g in groups:
        totals[g + "_hits"] = 0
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
                for group, needles in groups.items():
                    for item in needles:
                        for pos in _find_all(data, item["needle"]):
                            totals[group + "_hits"] += 1
                            lab = per_label.setdefault(
                                group, {"hits": 0})
                            lab["hits"] += 1
                            if len(details) < hit_cap:
                                details.append({
                                    "class": group,
                                    "form": item["form"],
                                    "pos": pos, "length": len(item["needle"]),
                                    "file": gz.name, "member": member.name})
    return {"capture_dir": capture_dir.name, "totals": totals,
            "per_label": per_label, "hit_details": details,
            "hit_details_truncated": len(details) >= hit_cap}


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
    ap.add_argument("--totp-seed-file", default="",
                    help="path to seed file; contents read as scan input")
    args = ap.parse_args()
    artifact = Path(args.artifact).resolve()
    for attr in ("licence_material", "licence_token", "seal_shard",
                 "table_shard", "release_pin", "totp_seed"):
        setattr(args, attr, _secret_arg_value(getattr(args, attr)))
    seed_text = args.totp_seed
    if not seed_text and args.totp_seed_file:
        seed_text = Path(args.totp_seed_file).read_text(encoding="utf-8")

    key, nonce, info = _payload_key(artifact, args)
    exp = info["expected"]
    parsed = info["envelope"]
    ct_len = parsed["ciphertext_len"]
    groups, needle_meta = _keystream_needles(key, nonce, ct_len,
                                           parsed["ciphertext"])

    capture_epochs = []
    for cd in args.capture_dirs:
        try:
            capture_epochs.append(_capture_epoch(Path(cd).resolve()))
        except (OSError, ValueError, KeyError):
            pass
    if seed_text and capture_epochs:
        groups["hotp_digest"] = _hotp_needles(seed_text, capture_epochs)

    groups.update(_provisioning_needles(exp))

    needle_count = sum(len(v) for v in groups.values())
    results = {
        "schema": SCHEMA,
        "artifact": artifact.name,
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "envelope": {
            "nonce": nonce.hex(),
            "ciphertext_len": ct_len,
            "keystream_blocks": (ct_len + 63) // 64,
            "payload_platform": info["platform"],
            "poly1305_tag_verified": True,
            "ciphertext_coincident_needles_excluded": needle_meta[
                "ciphertext_coincident_excluded"],
        },
        "needle_count": needle_count,
        "classes": {g: len(v) for g, v in sorted(groups.items())},
        "class_definitions": {
            "chacha20_state_block": "64-byte RFC 8439 initial state (constants||key||counter||nonce) for counters 0-4; embeds the key verbatim inside key-schedule layout",
            "poly1305_otk": "first 32 bytes of keystream block 0 — the Poly1305 one-time MAC key",
            "keystream_head": "first 8 keystream blocks contiguous (512 bytes)",
            "keystream_block_sampled": "every 32nd keystream block at fixed stride",
            "keystream_fragment_16b": "overlapping 16-byte windows of keystream blocks 1-4",
            "hotp_digest": "RFC 6238 HMAC-SHA1 outputs for gate counters in effect at each capture (+-4 steps)",
            "provisioning_input:*": "UTF-16LE/BE windows of canonical hex/text forms plus lower/upper hex of overlapping 8-byte raw windows, for secret inputs <= 1024 bytes",
        },
        "capture_gate_epochs": capture_epochs,
        "positive_control": _positive_control(groups),
        "captures": [],
    }
    for capture in args.capture_dirs:
        cap = Path(capture).resolve()
        results["captures"].append(_scan_capture(cap, groups))
    agg = {"capture_count": len(results["captures"])}
    for g in groups:
        agg[g + "_hits"] = sum(c_["totals"][g + "_hits"]
                               for c_ in results["captures"])
    agg["bytes_scanned"] = sum(c_["totals"]["bytes_scanned"]
                             for c_ in results["captures"])
    agg["members_scanned"] = sum(c_["totals"]["members_scanned"]
                                 for c_ in results["captures"])
    results["aggregate"] = agg
    text = json.dumps(results, indent=2, sort_keys=True,
                      default=lambda o: o.hex() if isinstance(o, bytes) else str(o)) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
