#!/usr/bin/env python3
"""Audit build-seed reuse against final effective native-payload keys.

Reads the operator G2/stage-3 evidence tree (G2_EVIDENCE_ROOT, G2_STAGE3_ROOT)
and writes build_seed_relationship_audit.json with NON-REVERSIBLE effective-key
fingerprints only. No seed, licence key material, shard, pin, or raw key is
emitted. The fingerprint is SHA-256 over a domain-prefixed final effective key
for the native-only/hybrid loader key derivation.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("ABSMAX_REPO_ROOT", str(HERE.parents[1])))
sys.path.insert(0, str(REPO))
from obfuscator.build_entropy import _derive  # noqa: E402
from obfuscator.key_emit import (  # noqa: E402
    apply_operator_key_mask, apply_pin_key_mask, derive_effective_key,
)

G2 = Path(os.environ.get("G2_EVIDENCE_ROOT", str(Path.home() / "absmax-bench-g2")))
S3 = Path(os.environ.get("G2_STAGE3_ROOT", str(Path.home() / "absmax-tmp" / "stage3-val")))


def blob_key(seed):
    return _derive(seed, "pipeline.hybrid.blob-key", 32, 0)


def build_id_for_seed(seed):
    return _derive(seed, "pipeline.hybrid.build-id", 8, 0).hex()


def read_pin(sec):
    for name in ("release.pin.hex", "provenance.public.hex"):
        p = sec / name
        if p.exists():
            return p.read_text().strip()
    return ""


def read_shard(sec, name):
    p = sec / name
    return p.read_text().strip() if p.exists() else ""


def main():
    centers = []
    for variant in ("absolute", "absolute-native-only",
                    "absolute-native-only-totp", "maximum-local",
                    "maximum-packed"):
        centers.append(("baseline/" + variant,
                        G2 / "raw/builds" / variant / "cipher",
                        G2 / "secrets" / variant / "cipher"))
        centers.append(("r1/" + variant,
                        G2 / "r1/raw/builds" / variant / "cipher",
                        G2 / "r1/secrets" / variant / "cipher"))
    centers.append(("remediate-validate/absolute-native-only",
                    G2 / "remediate-validate/raw/builds/absolute-native-only/cipher",
                    G2 / "remediate-validate/secrets/absolute-native-only/cipher"))
    centers.append(("stage3/absolute-native-only-totp",
                    S3 / "raw/builds/absolute-native-only-totp/cipher",
                    S3 / "secrets/absolute-native-only-totp/cipher"))
    records = []
    fingerprints = set()
    for artifact_id, raw, sec in centers:
        if not (raw / "build_command.json").exists() or not sec.is_dir():
            continue
        cmd = json.loads((raw / "build_command.json").read_text())
        seed = str((cmd.get("nonsecret_env_values") or {}).get("NX_BUILD_SEED") or "")
        if not seed:
            continue
        licence = json.loads((sec / "runtime.licence").read_text())["payload"]["key_material"]
        seal = read_shard(sec, "nx_seal_shard.hex")
        table = read_shard(sec, "nx_table_shard.hex")
        pin = read_pin(sec)
        effective = apply_pin_key_mask(
            apply_operator_key_mask(
                derive_effective_key(blob_key(seed), build_id_for_seed(seed), licence),
                seal, table),
            pin)
        fingerprint = hashlib.sha256(
            b"nx-audit-effective-key-fingerprint:" + effective).hexdigest()[:24]
        fingerprints.add(fingerprint)
        try:
            build_result = json.loads((raw / "build_result.json").read_text())
            artifact_sha = build_result.get("artifact_sha256")
        except Exception:
            artifact_sha = None
        records.append({
            "artifact_id": artifact_id,
            "artifact_sha256": artifact_sha,
            "effective_key_fingerprint": fingerprint,
            "licence_sha256": cmd.get("licence_sha256"),
        })
    out = {
        "schema": "absmax-g2-build-seed-relationship-audit/v1",
        "method": "Recompute the native-only/hybrid effective key from each historical build seed and its operator-held licence key material, seal/table shard, and release pin; publish only a domain-prefixed SHA-256 fingerprint. No secret material is emitted.",
        "records": len(records),
        "distinct_effective_key_fingerprints": len(fingerprints),
        "shared_historical_build_seed": True,
        "seed_value_published": False,
        "final_key_reuse_detected": len(fingerprints) != len(records),
        "nonce_note": "The native-only NXS1 envelope nonce is derived from key + context + plaintext digest; distinct effective keys therefore yield distinct nonces (collision negligible). The artifact-core ChaCha20-Poly1305 path is inactive in the evaluated native-only profile; its review remains pending.",
        "builds": records,
    }
    (HERE / "build_seed_relationship_audit.json").write_text(json.dumps(out, indent=2) + "\n")
    print("wrote build_seed_relationship_audit.json: %d builds, %d distinct effective keys"
          % (len(records), len(fingerprints)))


if __name__ == "__main__":
    main()
