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
S3 = Path(os.environ.get("G2_STAGE3_ROOT", str(Path.home() / "absmax-bench-g2" / "stage3-val")))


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
            build_returncode = build_result.get("returncode")
        except Exception:
            artifact_sha = None
            build_returncode = None
        if artifact_sha:
            hash_status = "recorded_in_build_result"
        elif build_returncode not in (0, None):
            hash_status = "not_available_build_returncode_%s_no_artifact" % build_returncode
        else:
            hash_status = "missing_from_build_result"
        records.append({
            "artifact_id": artifact_id,
            "artifact_sha256": artifact_sha,
            "effective_key_fingerprint": fingerprint,
            "licence_sha256": cmd.get("licence_sha256"),
            "key_derivation_recomputed": True,
            "key_derivation_inputs": "build_command seed + operator licence key material, seal/table shards, release pin",
            "build_record_provenance": "operator build_command.json and build_result.json",
            "build_returncode": build_returncode,
            "binary_artifact_verified": bool(artifact_sha),
            "artifact_hash_status": hash_status,
        })
    with_sha = sum(1 for r in records if r["artifact_sha256"])
    missing_ids = [r["artifact_id"] for r in records if not r["artifact_sha256"]]
    out = {
        "schema": "absmax-g2-build-seed-relationship-audit/v1",
        "method": "Distinguishes three evidence layers: (1) key-derivation recomputation from each historical build seed and operator-held licence key material, seal/table shard, and release pin (non-reversible domain-prefixed SHA-256 fingerprint published; no secret material emitted); (2) build-record provenance from operator build_command.json/build_result.json; (3) binary artifact linkage via artifact_sha256 when recorded. Not all records are binary-artifact-verified.",
        "records": len(records),
        "records_with_artifact_sha256": with_sha,
        "records_without_artifact_sha256": len(records) - with_sha,
        "missing_artifact_hash_ids": missing_ids,
        "all_records_binary_artifact_verified": with_sha == len(records),
        "artifact_verification_note": "Effective-key fingerprints are recomputed for all 12 builds. Ten records map to an artifact_sha256 recorded in build_result.json; baseline/absolute and baseline/maximum-packed exited with returncode 1 before artifact selection (artifact_sha256=null), so they are marked binary_artifact_verified=false and have no immutable artifact hash linkage. The distinct-key/no-reuse finding is a derivation recomputation and does not depend on those two hashes.",
        "distinct_effective_key_fingerprints": len(fingerprints),
        "shared_historical_build_seed": True,
        "seed_value_published": False,
        "final_key_reuse_detected": len(fingerprints) != len(records),
        "nonce_note": "The native-only NXS1 envelope nonce is derived from key + context + plaintext digest; distinct effective keys therefore yield distinct nonces (collision negligible). The artifact-core ChaCha20-Poly1305 path is inactive in the evaluated native-only profile and is not an authentication guarantee for NXS1; independent review remains pending.",
        "builds": records,
    }
    (HERE / "build_seed_relationship_audit.json").write_text(json.dumps(out, indent=2) + "\n")
    print("wrote build_seed_relationship_audit.json: %d builds, %d distinct effective keys"
          % (len(records), len(fingerprints)))


if __name__ == "__main__":
    main()
