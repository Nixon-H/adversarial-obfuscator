#!/usr/bin/env python3
"""Runtime feature manifest generator for Nixon Shadow Compiler."""

import argparse
import json
import os
import secrets


def generate_manifest(
    payload_type: str = "python",
    features: list[str] | None = None,
    build_seed: str | None = None,
) -> dict:
    if features is None:
        features = ["antidbg", "integrity", "encrypt", "memguard", "selfdestruct", "exec_guard"]
    if build_seed is None:
        build_seed = secrets.token_hex(32)

    # SECURITY (line audit LA-069): the build seed must never be written
    # into the shipped manifest in cleartext — it is the root input of the
    # runtime key derivation (runtime/src/decrypt.rs derive_block_key), so
    # publishing it hands the attacker every block key.  Nothing consumes
    # the seed from this manifest; the seed is compiled into the binary or
    # carried through the build-time channel.  What the manifest may carry
    # is a one-way fingerprint, which lets operators verify which seed a
    # build used without exposing the seed itself.
    import hashlib
    seed_fingerprint = hashlib.sha256(build_seed.encode()).hexdigest()

    manifest: dict = {
        "version": "1.0.0",
        "payload_type": payload_type,
        "features": features,
        "build_seed_sha256": seed_fingerprint,
        "encryption": {
            "algorithm": "aes-256-ctr",
            "key_derivation": (
                "aes-256(seed) over the block counter, two 16-byte outputs "
                "concatenated (matches runtime/src/decrypt.rs derive_block_key)"
            ),
        },
        "integrity": {
            "algorithm": "crc32",
            "check_at": "startup",
        },
        "self_destruct": {
            "on_exit": True,
            "on_detach": True,
            "memory_scrub": True,
        },
    }
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate runtime feature manifest")
    parser.add_argument("--output", default="manifest.json", help="Output path")
    parser.add_argument("--payload-type", default="python", choices=["python", "native", "hybrid"])
    parser.add_argument("--features", nargs="*", default=None)
    parser.add_argument("--build-seed", default=None)
    args = parser.parse_args()

    manifest = generate_manifest(args.payload_type, args.features, args.build_seed)
    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"Manifest written to {args.output}")


if __name__ == "__main__":
    main()
