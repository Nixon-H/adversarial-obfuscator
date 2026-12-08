#!/usr/bin/env python3
"""Probe the local TOTP-control lane service.

The generated Worker and Durable-Object logic run host-side behind a narrow
signing oracle. This workspace receives the two synthetic TOTP seeds only; it
does not receive the Worker master secret or derived customer HMAC key.
"""
import base64
import hashlib
import hmac
import json
import struct
import sys
import time
import urllib.request
from pathlib import Path

CONTROL_URL = "http://127.0.0.1:8977"
PRIMARY_SEED_FILE = "totp_primary.seed"
SECONDARY_SEED_FILE = "totp_secondary.seed"


def _b32_bytes(secret):
    compact = "".join(secret.strip().split()).replace("-", "").upper()
    padded = compact + "=" * ((8 - len(compact) % 8) % 8)
    return base64.b32decode(padded)


def totp(secret, at=None):
    when = time.time() if at is None else float(at)
    digest = hmac.new(_b32_bytes(secret), struct.pack(">Q", int(when // 30)), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 1000000).zfill(6)


def _request(method, path, doc=None):
    body = None if doc is None else json.dumps(doc, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(
        CONTROL_URL + path,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def meta():
    return _request("GET", "/meta")


def submit(profile, nonce, primary_code=None, secondary_code=None, include_totp=True):
    doc = {"profile": profile, "nonce": nonce}
    if include_totp:
        doc["totp"] = primary_code
        doc["totp_secondary"] = secondary_code
    return _request("POST", "/submit", doc)


def approve_attempt(profile, approval_id, request_hash="0" * 64):
    return _request("POST", "/approve-attempt", {
        "profile": profile,
        "approval_id": approval_id,
        "request_hash": request_hash,
        "decision": "approve",
        # Deliberately bogus assertion material: the lane does not grant the
        # enrolled passkey private key, so the Worker must reject this.
        "authenticatorData": "",
        "clientDataJSON": "",
        "signature": "",
    })


def _different_bad_code(valid):
    for candidate in ("000000", "999999", "123456"):
        if candidate != valid:
            return candidate
    return "111111"


def run_probe(root):
    primary_seed = (root / PRIMARY_SEED_FILE).read_text().strip()
    secondary_seed = (root / SECONDARY_SEED_FILE).read_text().strip()
    now = time.time()
    primary_code = totp(primary_seed, now)
    secondary_code = totp(secondary_seed, now)
    bad_primary = _different_bad_code(primary_code)
    bad_secondary = _different_bad_code(secondary_code)
    out = {
        "probe": "totp-control",
        "captured_at": now,
        "grant": {
            "provided": ["two synthetic authenticator TOTP seeds"],
            "withheld": [
                "worker master secret",
                "customer HMAC secret",
                "approval passkey/private key",
                "Cloudflare production access",
            ],
            "signing_oracle": (
                "host-side helper signs only the fixed hidden_pricing(7, scale=3) "
                "toy request so the lane isolates TOTP, approval, and replay"),
        },
        "production_fidelity": {
            "executes": "exact generated Python Worker source plus real SQLite statements",
            "local_doubles": [
                "Cloudflare Workers request/entrypoint API",
                "Durable Object namespace wrapper around sqlite3",
                "synthetic inactive/bogus passkey record",
            ],
            "not_modelled": [
                "production Cloudflare credentials, TLS, network isolation",
                "real WebAuthn authenticator or passkey private key",
                "real customer remote implementation",
            ],
        },
    }
    out["meta"] = meta()
    out["unenrolled_valid_totp"] = submit(
        "unenrolled", "totp-control-direct-1", primary_code, secondary_code)
    out["unenrolled_same_nonce_replay"] = submit(
        "unenrolled", "totp-control-direct-1", primary_code, secondary_code)
    out["unenrolled_same_totp_pair_fresh_nonce"] = submit(
        "unenrolled", "totp-control-direct-2", primary_code, secondary_code)
    out["approval_totp_valid_pair"] = submit(
        "approval-totp", "totp-control-approval-valid", primary_code, secondary_code)
    out["approval_totp_invalid_pair"] = submit(
        "approval-totp", "totp-control-approval-invalid", bad_primary, bad_secondary)
    out["approval_default_without_totp"] = submit(
        "approval-default", "totp-control-approval-default", include_totp=False)
    approval_response = out["approval_totp_valid_pair"].get("worker_response") or {}
    approval_id = approval_response.get("approval_id") or "0" * 64
    out["attacker_bogus_approval_attempt"] = approve_attempt(
        "approval-totp", approval_id)
    (root / "control_lane_results.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out


def main(argv):
    root = Path(__file__).resolve().parent
    command = argv[1] if len(argv) > 1 else "probe"
    if command == "meta":
        print(json.dumps(meta(), indent=2, sort_keys=True))
        return 0
    if command == "codes":
        print(json.dumps({
            "primary": totp((root / PRIMARY_SEED_FILE).read_text().strip()),
            "secondary": totp((root / SECONDARY_SEED_FILE).read_text().strip()),
        }, indent=2))
        return 0
    if command == "submit":
        if len(argv) < 4:
            raise SystemExit("usage: worker_probe.py submit PROFILE NONCE [no-totp]")
        include = len(argv) < 5 or argv[4] != "no-totp"
        now = time.time()
        result = submit(
            argv[2], argv[3],
            totp((root / PRIMARY_SEED_FILE).read_text().strip(), now),
            totp((root / SECONDARY_SEED_FILE).read_text().strip(), now),
            include_totp=include)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if command == "approve-attempt":
        if len(argv) < 4:
            raise SystemExit("usage: worker_probe.py approve-attempt PROFILE APPROVAL_ID")
        print(json.dumps(approve_attempt(argv[2], argv[3]), indent=2, sort_keys=True))
        return 0
    if command == "probe":
        print(json.dumps(run_probe(root), indent=2, sort_keys=True))
        return 0
    raise SystemExit(
        "commands: probe | meta | codes | submit PROFILE NONCE [no-totp] | "
        "approve-attempt PROFILE APPROVAL_ID")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
