#!/usr/bin/env python3
"""Generate operator-side Cloudflare remote-execution profiles.

The generated worker projects and provisioning material are written outside the
repository by default because they contain confidential operator-side payload
implementations and customer enrolment material. This script does not deploy to
Cloudflare and does not require or store a Cloudflare API token.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.cloudflare_remote import (  # noqa: E402
    write_cloudflare_worker,
    write_customer_provisioning,
    write_master_provisioning,
)
from obfuscator.remote_exec import split_module  # noqa: E402

DEFAULT_OUT = Path("/home/nixon/absmax-scratch/cloudflare-remote-profiles")
CUSTOMER_ID = "cipher-customer"

PROFILES = {
    "absolute-maximum": {
        "worker_name": "nx-abs-max-cipher",
        "source": ROOT / "re-bench/builds/absolute/cipher/cipher.py",
    },
    "local-maximum": {
        "worker_name": "nx-local-max-cipher",
        "source": ROOT / "re-bench/builds/maximum-local/cipher/cipher.py",
    },
    "cloud-maximum": {
        "worker_name": "nx-cloud-max-cipher",
        "source": ROOT / "re-bench/builds/maximum-cloud/cipher/cipher.py",
    },
}

REMOTE_PAYLOAD_TEMPLATE = '''from obfuscator.remote_exec import remote


@remote
def keystream_hex(seed_hex, n):
    # LA-1198: same hardening as seal_hex -- HKDF-separated stream key so a
    # caller-controlled seed cannot interact with the MAC key.
    import hmac
    import hashlib
    KEY = {key_literal}
    seed = bytes.fromhex(seed_hex)
    stream_key = hmac.new(KEY + seed, b"stream-key-separation", hashlib.sha256).digest()
    out = bytearray()
    c = 0
    while len(out) < n:
        out.extend(hashlib.sha256(stream_key + c.to_bytes(4, "big")).digest())
        c += 1
    return bytes(out[:n]).hex()


_USED_NONCES = set()


@remote
def seal_hex(data_hex, nonce_hex):
    # LA-1198: the original ad-hoc construction shared one key between the
    # keystream and the MAC, enforced nothing about nonce reuse (two-time
    # pad on reuse -- catastrophic), and carried no associated data.  The
    # worker runtime constrains us to stdlib, so this is the hardened
    # stdlib shape: HKDF-separated encryption/MAC keys, enforced nonce
    # uniqueness, encrypt-then-MAC over (nonce || body).  It remains a
    # NON-STANDARD construction -- see security_status in the profile.
    import hmac
    import hashlib
    KEY = {key_literal}
    data = bytes.fromhex(data_hex)
    nonce = bytes.fromhex(nonce_hex)
    if nonce in _USED_NONCES:
        raise SystemExit("nonce reuse refused: keystream reuse would "
                         "expose plaintexts (two-time pad)")
    _USED_NONCES.add(nonce)
    ikm = KEY + nonce
    enc_key = hmac.new(ikm, b"enc-key-separation", hashlib.sha256).digest()
    mac_key = hmac.new(ikm, b"mac-key-separation", hashlib.sha256).digest()
    ks = bytearray()
    c = 0
    while len(ks) < len(data):
        ks.extend(hashlib.sha256(enc_key + c.to_bytes(4, "big")).digest())
        c += 1
    body = bytes(a ^ b for a, b in zip(data, ks))
    tag = hmac.new(mac_key, nonce + body, hashlib.sha256).digest()
    return (tag + body).hex()


def keystream(seed, n):
    return bytes.fromhex(keystream_hex(seed.hex(), n))


def seal(data, nonce):
    return bytes.fromhex(seal_hex(data.hex(), nonce.hex()))


def main():
    print("SEALED", seal(b"plugin-payload", b"n" * 16).hex()[:32])


if __name__ == "__main__":
    main()
'''

DEPLOY_SCRIPT = '''#!/bin/sh
set -eu

CF_CONFIG_DIR="$HOME/.config/cloudflare"
if [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ] && [ -r "$CF_CONFIG_DIR/account_id" ]; then
    CLOUDFLARE_ACCOUNT_ID=$(cat "$CF_CONFIG_DIR/account_id")
    export CLOUDFLARE_ACCOUNT_ID
fi
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] && [ -z "${CF_API_TOKEN:-}" ] && [ -r "$CF_CONFIG_DIR/api_token" ]; then
    CLOUDFLARE_API_TOKEN=$(cat "$CF_CONFIG_DIR/api_token")
    export CLOUDFLARE_API_TOKEN
fi
if [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]; then
    echo "CLOUDFLARE_ACCOUNT_ID is required" >&2
    exit 2
fi
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ]; then
    if [ -n "${CF_API_TOKEN:-}" ]; then
        export CLOUDFLARE_API_TOKEN="$CF_API_TOKEN"
    else
        echo "CLOUDFLARE_API_TOKEN or CF_API_TOKEN is required" >&2
        exit 2
    fi
fi

PROFILE_ROOT=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
cd "$PROFILE_ROOT/worker"
uvx --from workers-py==1.0.0 pywrangler deploy  # LA-1200: pinned; refresh deliberately
python3 - "$PROFILE_ROOT/provisioning/master-provisioning.json" <<'PY' | uvx --from workers-py==1.0.0 pywrangler secret put NIXON_REMOTE_MASTER_SECRET
import json
import sys
with open(sys.argv[1], "r", encoding="utf-8") as handle:
    print(json.load(handle)["master_secret"])
PY
'''


def _write_private(path: Path, text: str, executable: bool = False, overwrite: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # LA-1199: partial output made profiles unusable until manually deleted.
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if overwrite else os.O_EXCL)
    try:
        fd = os.open(str(path), flags, 0o600)
    except FileExistsError:
        raise SystemExit(
            "output already exists at %s -- a partial generation is present. "
            "Re-run with overwrite enabled or remove the tree." % path)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    if executable:
        os.chmod(path, 0o700)


def _chmod_private_tree(root: Path) -> None:
    for current, directories, files in os.walk(root):
        os.chmod(current, 0o700)
        for directory in directories:
            os.chmod(Path(current) / directory, 0o700)
        for filename in files:
            mode = 0o700 if filename.endswith(".sh") else 0o600
            os.chmod(Path(current) / filename, mode)


def _extract_key_literal(source_text: str, source_path: Path) -> str:
    match = re.search(r"^KEY\s*=\s*(b(?:\"[^\"\\n]*\"|'[^'\\n]*'))\s*$",
                      source_text, re.MULTILINE)
    if not match:
        raise ValueError("could not find simple KEY bytes assignment in %s" % source_path)
    return match.group(1)


def _load_master_secret(path: Path) -> str:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle).get("master_secret", "")
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError("master provisioning file is malformed: %s" % path)
    return value


def create_profile(profile: str, spec: dict, out_root: Path, overwrite: bool = False) -> dict:
    source_path = Path(spec["source"])
    source_text = source_path.read_text(encoding="utf-8")
    key_literal = _extract_key_literal(source_text, source_path)
    remote_source = REMOTE_PAYLOAD_TEMPLATE.format(key_literal=key_literal)
    client_source, remote_functions = split_module(remote_source)
    if len(remote_functions) != 2:
        raise ValueError("expected two remote functions for %s" % profile)
    if "cipher-master" in client_source:
        raise ValueError("client split retained the payload key for %s" % profile)

    profile_root = out_root / profile
    payload_dir = profile_root / "payload"
    worker_dir = profile_root / "worker"
    provisioning_dir = profile_root / "provisioning"
    if worker_dir.exists():
        if overwrite:
            import shutil as _sh
            _sh.rmtree(worker_dir)
        else:
            raise SystemExit(
                "worker output already exists: %s -- a partial generation is "
                "present. Re-run with overwrite enabled or remove the tree." % worker_dir)

    _write_private(payload_dir / "cipher_remote_operator_source.py", remote_source, overwrite=overwrite)
    _write_private(payload_dir / "cipher_client_preview.py", client_source, overwrite=overwrite)
    write_cloudflare_worker(remote_functions, str(worker_dir),
                            worker_name=spec["worker_name"])

    master_path = provisioning_dir / "master-provisioning.json"
    customer_path = provisioning_dir / ("customer-%s-provisioning.json" % CUSTOMER_ID)
    if not master_path.exists():
        write_master_provisioning(str(master_path))
    if not customer_path.exists():
        write_customer_provisioning(
            str(customer_path), master_secret=_load_master_secret(master_path),
            customer_id=CUSTOMER_ID,
            label_prefix=spec["worker_name"])

    deploy_path = profile_root / "deploy-and-configure.sh"
    _write_private(deploy_path, DEPLOY_SCRIPT, executable=True, overwrite=overwrite)

    return {
        "profile": profile,
        "worker_name": spec["worker_name"],
        "source_reference": str(source_path),
        "operator_payload_source": str(payload_dir / "cipher_remote_operator_source.py"),
        "client_preview": str(payload_dir / "cipher_client_preview.py"),
        "worker_project": str(worker_dir),
        "worker_entrypoint": str(worker_dir / "src" / "entry.py"),
        "worker_remote_implementation": str(worker_dir / "src" / "remote_impl.py"),
        "master_provisioning": str(master_path),
        "customer_provisioning": str(customer_path),
        "deploy_script": str(deploy_path),
        "customer_id": CUSTOMER_ID,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-root", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    out_root = Path(args.out_root).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    os.chmod(out_root, 0o700)

    records = []
    for profile, spec in PROFILES.items():
        records.append(create_profile(profile, spec, out_root))
    manifest_path = out_root / "manifest.json"
    manifest = {
        "schema": "nixon-cloudflare-remote-profiles-v1",
        "customer_id": CUSTOMER_ID,
        "profiles": records,
        "deployment_boundary": (
            "Worker projects and customer/TOTP provisioning are generated locally. "
            "Public Cloudflare deployment requires a rotated API token supplied "
            "through CLOUDFLARE_API_TOKEN or CF_API_TOKEN at runtime; no token is "
            "stored by this generator."
        ),
    }
    _write_private(manifest_path, json.dumps(manifest, indent=2) + "\n")
    _chmod_private_tree(out_root)
    print(manifest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
