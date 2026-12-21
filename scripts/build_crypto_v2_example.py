#!/usr/bin/env python3
"""Build, verify and record a reproducible nx-crypto-v2 example artifact.

The build uses the real pipeline (Cython native compilation, hybrid loader,
HKDF-SHA256 key schedule, ChaCha20-Poly1305 envelope) and verifies the shipped
artifact against its manifest.  Build output goes to an ignored directory under
``build/`` unless ``--out-dir`` is given.

Note on reproducibility: the v2 profile deliberately generates a fresh
OS-random 96-bit nonce for every envelope.  Re-running this script therefore
produces a semantically equivalent but not bit-identical artifact; deterministic
reproducibility is provided by the fixed known-answer vectors in
``tests/fixtures/crypto_profile_v2_vectors.json``.  This script is the
reproducible *procedure* for building and checking an example artifact.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ROOT / "examples" / "crypto_v2_demo.py"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(ROOT / "build" / "crypto_v2_example"))
    ap.add_argument("--summary", default="")
    args = ap.parse_args()

    out = Path(args.out_dir).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    payload = out / "crypto_v2_demo.py"
    shutil.copy2(PAYLOAD, payload)

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["NIXON_LOG_REDIRECT"] = "0"
    for var in ("NIXON_RELEASE_PIN", "NIXON_PROVENANCE_PUBKEY",
                "NX_SEAL_SHARD", "NX_TABLE_SHARD", "NIXON_LICENCE"):
        env.pop(var, None)

    started = time.perf_counter()
    cmd = [
        sys.executable, "-m", "obfuscator.core.pipeline", "build",
        str(payload), "--skip-cloud", "--in-place",
        "--package", "native-only", "--crypto-profile", "v2",
    ]
    build = subprocess.run(cmd, cwd=str(out), env=env,
                           capture_output=True, text=True, timeout=900)
    elapsed = time.perf_counter() - started
    (out / "build.log").write_text(build.stdout + "\n" + build.stderr,
                                   encoding="utf-8")
    if build.returncode != 0:
        sys.stderr.write(build.stdout[-4000:] + "\n" + build.stderr[-4000:])
        return 1

    dist = out / "dist"
    artifacts = [p for p in sorted(dist.glob("*_protected.py"))
                 if "_dbg" not in p.name]
    if not artifacts:
        sys.stderr.write("no protected artifact produced\n")
        return 1
    artifact = artifacts[-1]
    text = artifact.read_text(encoding="utf-8")
    manifest_path = Path(str(artifact) + ".build-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    crypto = manifest.get("crypto") or {}
    checks = {
        "artifact_has_nxae_magic": "NXAE" in text,
        "artifact_has_profile_id": "nx-crypto-v2" in text,
        "manifest_profile_v2": crypto.get("profile") == "nx-crypto-v2",
        "manifest_envelope_v2": crypto.get("envelope_format") == "NXAE2",
        "manifest_kdf_hkdf": crypto.get("kdf") == "hkdf-sha256",
        "manifest_aead_chacha": crypto.get("aead") == "chacha20-poly1305",
        "metadata_mac_present": bool(crypto.get("metadata_mac")),
        "no_legacy_fallback_sentinel": 'FALLBACK_BLOB = "DISABLED"' in text,
    }
    if not all(checks.values()):
        sys.stderr.write("example verification failed: %r\n" % (checks,))
        return 1

    run = subprocess.run([sys.executable, str(artifact)], cwd=str(dist),
                         env=env, capture_output=True, text=True, timeout=300)
    if run.returncode != 0 or "CRYPTO_V2_DEMO_OK" not in run.stdout:
        sys.stderr.write("example execution failed rc=%s\n%s\n%s\n"
                         % (run.returncode, run.stdout[-2000:],
                            run.stderr[-2000:]))
        return 1

    summary = {
        "schema": "nx-crypto-v2-example-build/v1",
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command": cmd,
        "build_seconds": round(elapsed, 3),
        "artifact": {
            "path": str(artifact),
            "name": artifact.name,
            "bytes": artifact.stat().st_size,
            "sha256": _sha256(artifact),
        },
        "manifest": {
            "path": str(manifest_path),
            "sha256": _sha256(manifest_path),
            "profile": crypto.get("profile"),
            "envelope_format": crypto.get("envelope_format"),
            "build_id": crypto.get("build_id"),
            "platforms": sorted((crypto.get("platforms") or {}).keys()),
            "metadata_mac": crypto.get("metadata_mac"),
            "contexts": crypto.get("contexts"),
        },
        "checks": checks,
        "execution": {
            "returncode": run.returncode,
            "stdout": run.stdout.strip().splitlines()[-5:],
        },
        "bit_reproducibility_note": (
            "Nonce is fresh OS-random by design, so repeated builds differ "
            "byte-for-byte; deterministic vectors are in "
            "tests/fixtures/crypto_profile_v2_vectors.json."
        ),
    }
    if args.summary:
        sp = Path(args.summary)
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
