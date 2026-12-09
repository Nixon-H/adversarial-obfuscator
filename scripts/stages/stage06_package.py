"""
stage06_package.py

Purpose:
Packages build artifacts into BUILD_DIR: copies the obfuscated payload,
optionally the original, and the config.  Also applies optional extras
such as timing traps, silent degradation, ledger integrity, attestation,
HPC entanglement, replay poison, and ORAM configuration.

Architectural Role:
Post-processing phase that organizes build output and generates
supplementary runtime configuration files.

Execution Context:
Called from build.py after payload generation and before cleanup.

Dependencies:
json, os, shutil, ..common, obfuscator.*, scripts.*

Security Relevance:
Optional extras harden runtime resilience (timing traps, attestation,
replay poisoning) and provide integrity proofs.
"""

import json
import os
import shutil

from ..common import log, atomic_write, BUILD_DIR, CONFIG_FILE


def stage_package(payload, obfuscated_output, obfuscated_name, opts):
    """
    Copy artifacts into BUILD_DIR and optionally include the original.

    Args:
        payload: original source path
        obfuscated_output: temp obfuscated file to move
        obfuscated_name: destination filename in BUILD_DIR
        opts: argparse.Namespace (checks include_original)
    """
    log("PACKAGE", "Packaging build artifacts...")
    os.makedirs(BUILD_DIR, exist_ok=True)

    if os.path.exists(obfuscated_output):
        dst = os.path.join(BUILD_DIR, obfuscated_name)
        # -o build/<name>_obfuscated.py is the documented output shape: the
        # staging file IS the destination then, and copy2 onto itself raises
        # SameFileError mid-build.
        _same = os.path.abspath(obfuscated_output) == os.path.abspath(dst)
        if not _same:
            shutil.copy2(obfuscated_output, dst)
        log("PACKAGE", f"  Payload: {dst}")
        # LA-347: when -o already names the documented destination shape,
        # the staging file IS the final artifact -- removing it here
        # deleted the build's only output immediately after logging it
        # as present.  Only a genuinely distinct staging file may go.
        if not _same:
            os.remove(obfuscated_output)
        # Phase-4 wiring + ADR-0005: optional artifact signing sidecar
        # (best-effort, never fails the build). --sign-key-env names an env
        # var holding a hex key; the packaged payload is signed with
        # metadata binding (repo/commit/build-id/platform) to
        # <file>.sig.json. Legacy bytes-only sigs still verify (weaker).
        # An Ed25519 private key (NIXON_ARTIFACT_ED25519_KEY) is used
        # when configured, so the verifier needs only a public key.
        try:
            _sign_env = str(getattr(opts, "sign_key_env", "") or "")
            _raw_key = os.environ.get(_sign_env, "") if _sign_env else ""
            from scripts.artifact_sign import (
                sign_artifact_auto as _phase4_sign,
                default_metadata as _phase4_meta,
                write_sidecar as _phase4_write,
                resolve_ed25519_private_key as _phase4_ed_priv,
            )
            # An Ed25519 private key alone is enough to sign: the
            # verifier then needs only the matching public key.
            _ed_priv = _phase4_ed_priv()
            if _raw_key or _ed_priv is not None:
                try:
                    _meta = _phase4_meta(extra={
                        "build_id": str(getattr(opts, "build_id", "") or ""),
                        "file": os.path.basename(dst),
                    })
                    _key = bytes.fromhex(_raw_key) if _raw_key else None
                    _sig = _phase4_sign(dst, _key, _meta)
                    if _sig is None:
                        raise RuntimeError("no signing key")
                    _sidecar = _phase4_write(dst, _sig)
                    log("PACKAGE", f"  Signed: {_sidecar}")
                except Exception as _se:
                    log("PACKAGE", f"  Signing failed (non-fatal): {_se}")
            elif _sign_env:
                # LA-1396: the operator configured signing but the key is
                # absent -- the artifact ships unsigned. A routine PACKAGE
                # line is invisible in build noise; this is a trust-relevant
                # misconfiguration and must be unmissable.
                log("WARNING", f"  *** SIGNING CONFIGURED BUT KEY MISSING: "
                    f"env {_sign_env!r} is empty/unset -- artifact ships "
                    f"UNSIGNED. Set the key or drop --sign-key-env. ***")
        except Exception as _sign_outer:
            log("PACKAGE", f"  Signing sidecar skipped (non-fatal): {_sign_outer}")

    # --include-original is a retired plaintext-copy spelling: the build CLI
    # no longer creates the attribute at all.  Packaging must therefore treat
    # absence as false rather than crashing after the compile stages finish.
    if getattr(opts, "include_original", False):
        dst = os.path.join(BUILD_DIR, f"original_{os.path.basename(payload)}")
        shutil.copy2(payload, dst)
        log("PACKAGE", f"  Original: {dst}")

    if os.path.exists(CONFIG_FILE):
        dst = os.path.join(BUILD_DIR, "orbital-relay.json")
        shutil.copy2(CONFIG_FILE, dst)
        log("PACKAGE", f"  Config: {dst}")

    log("PACKAGE", f"  Build dir: {BUILD_DIR}")
    for f in sorted(os.listdir(BUILD_DIR)):
        fp = os.path.join(BUILD_DIR, f)
        if os.path.isfile(fp) and not f.endswith(".so"):
            log("PACKAGE", f"    {f:40s} {os.path.getsize(fp)/1024:.1f}KB")

    # Emit the artefact manifest: what this build actually put in the
    # artefact (file hash, loader gates present, exported C symbols,
    # Rust modules reachable and the flags that are on).
    # scripts/classify_features.py reads it to answer "exercised", so
    # the feature report is generated from the build instead of from
    # filenames.
    try:
        from scripts.artifacts.manifest import write_manifest
        _artefact = os.path.join(BUILD_DIR, obfuscated_name)
        _mpath = write_manifest(BUILD_DIR, _artefact)
        with open(_mpath, encoding='utf-8') as _mf:
            _m = json.load(_mf)
        log("PACKAGE", "  Manifest: %s (%d loader gates, %d C symbols, %d features)"
            % (os.path.basename(_mpath), len(_m["loader_gates"]),
               len(_m["c_symbols"]), len(_m["features"])))
    except Exception as _me:
        log("PACKAGE", f"  Manifest skipped (non-fatal): {_me}")


def stage_optional_extras(cfg):
    """
    Apply optional build extras from the pipeline configuration.

    Iterates enabled features in cfg["extras"]["features"] and calls
    the corresponding private helper for each.

    Args:
        cfg: pipeline configuration dict
    """
    extras = cfg.get("extras", {})
    if not extras.get("enabled", False):
        log("SKIP", "Optional extras not enabled")
        return

    log("EXTRAS", "Applying optional extras...")

    features = extras.get("features", {})
    for feature, enabled in features.items():
        if enabled:
            log("EXTRAS", f"  + {feature}")

            if feature == "timing_traps":
                _run_extra_timing_traps(cfg)
            elif feature == "silent_degradation":
                _run_extra_silent_degradation(cfg)
            elif feature == "ledger_integrity":
                _run_extra_ledger_integrity(cfg)
            elif feature == "hpc_entanglement":
                _run_extra_hpc_entanglement(cfg)
            elif feature == "attestation":
                _run_extra_attestation(cfg)
            elif feature == "replay_poison":
                _run_extra_replay_poison(cfg)
            elif feature == "oram":
                _run_extra_oram(cfg)
        else:
            log("EXTRAS", f"  - {feature} (disabled)")


def _run_extra_timing_traps(cfg):
    log("EXTRAS", "  Generating RDTSC timing traps...")
    try:
        from obfuscator.timing_traps import generate_rdtsc_ir_pattern
        pattern = generate_rdtsc_ir_pattern({"threshold": 1000})
        trap_path = os.path.join(BUILD_DIR, "timing_trap.ir")
        atomic_write(trap_path, pattern)
        log("EXTRAS", f"  Timing trap IR written to {trap_path}")
    except ImportError:
        log("SKIP", "obfuscator.timing_traps not available")


def _run_extra_silent_degradation(cfg):
    log("EXTRAS", "  Generating silent degradation config...")
    deg_config = {
        "enabled": True,
        "corruption_mode": "bit_flip",
        "trigger": "timing_violation",
    }
    deg_path = os.path.join(BUILD_DIR, "degradation_config.json")
    atomic_write(deg_path, json.dumps(deg_config, indent=2))
    log("EXTRAS", f"  Degradation config written to {deg_path}")


def _run_extra_ledger_integrity(cfg):
    log("EXTRAS", "  Generating ledger integrity proof...")
    try:
        from scripts.ledger_proof import generate_ledger_proof
        binary_path = os.path.join(BUILD_DIR, "program.o")
        if os.path.exists(binary_path):
            # Use the custody-preserving generator: the compute/payload
            # primitives alone discard the symmetric seed, making the emitted
            # proof impossible to authenticate later (the LA-659 failure
            # shape).  The generator persists verifier-side seed material
            # atomically beside the payload.
            payload = generate_ledger_proof(binary_path, BUILD_DIR)
            proof_path = os.path.join(BUILD_DIR, "ledger_proof.bin")
            log("EXTRAS", f"  Ledger proof written to {proof_path} ({len(payload)} bytes)")
        else:
            log("SKIP", f"  Binary not found at {binary_path}, skipping ledger proof")
    except ImportError:
        log("SKIP", "scripts.ledger_proof not available")


def _run_extra_attestation(cfg):
    log("EXTRAS", "  Generating attestation engine config...")
    att_config = {
        "enabled": True,
        "entangled_rounds": 10,
        "challenge_interval_us": (1000, 5000),
        "self_destruct_on_fail": True,
        "whitebox_branch_tags": True,
        "region_hash_bits": 64,
    }
    att_path = os.path.join(BUILD_DIR, "attestation_config.json")
    atomic_write(att_path, json.dumps(att_config, indent=2))
    log("EXTRAS", f"  Attestation config written to {att_path}")


def _run_extra_hpc_entanglement(cfg):
    log("EXTRAS", "  Generating HPC entanglement config...")
    hpc_config = {
        "enabled": True,
        "hpc_seed": int.from_bytes(os.urandom(8), "big"),
        "detection_mode": "cache_misses",
    }
    hpc_path = os.path.join(BUILD_DIR, "hpc_config.json")
    atomic_write(hpc_path, json.dumps(hpc_config, indent=2))
    log("EXTRAS", f"  HPC config written to {hpc_path}")


def _run_extra_replay_poison(cfg):
    log("EXTRAS", "  Generating replay poison config...")
    try:
        from obfuscator.replay_poison import generate_rdrand_ir_stub
        stub = generate_rdrand_ir_stub()
        stub_path = os.path.join(BUILD_DIR, "rdrand_stub.ll")
        atomic_write(stub_path, stub)
        log("EXTRAS", f"  RDRAND IR stub written to {stub_path}")
    except ImportError:
        log("SKIP", "  obfuscator.replay_poison not available")
    rp_config = {"enabled": True, "poison_probability": 1.0 / 1024.0}
    rp_path = os.path.join(BUILD_DIR, "replay_poison_config.json")
    atomic_write(rp_path, json.dumps(rp_config, indent=2))
    log("EXTRAS", f"  Replay poison config written to {rp_path}")


def _run_extra_oram(cfg):
    log("EXTRAS", "  Generating ORAM config...")
    oram_config = {
        "enabled": True,
        "tree_height": 8,
        "block_size": 64,
        "num_blocks": 256,
    }
    try:
        from irgen.oram import generate_oram_config
        oram_config = generate_oram_config([], 256)
    except ImportError:
        pass
    oram_path = os.path.join(BUILD_DIR, "oram_config.json")
    atomic_write(oram_path, json.dumps(oram_config, indent=2))
    log("EXTRAS", f"  ORAM config written to {oram_path}")
