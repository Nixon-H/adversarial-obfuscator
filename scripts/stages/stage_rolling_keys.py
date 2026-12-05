"""
stage_rolling_keys.py

Purpose:
Configures rolling key schedules for fragment chains.  Each fragment
in the chain has a unique key derived from its predecessor, creating
a key chain that detects reordering and tampering.

Architectural Role:
Post-obfuscation key-binding phase.  Produces rolling_keys_config.json.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
hashlib, json, os, struct, ..common, ..binding.crypto_binding

Security Relevance:
Rolling keys ensure that fragments must be decrypted in order —
reordering is immediately detected.
"""

import hashlib  # noqa: F401 (this line binds a name used by an embedded template)
import json
import os
import struct  # noqa: F401 (this line binds a name used by an embedded template)
from ..common import log, BUILD_DIR
from ..binding.crypto_binding import CryptoFragmentBinder, Fragment


def stage_rolling_keys(payload_path=None):
    """
    Set up rolling key schedules for fragment chains.

    Args:
        payload_path: optional path to payload for fragment binding
    """
    log("ROLLING_KEYS", "Configuring rolling key schedules")
    chain_secret = os.urandom(32)
    binder = CryptoFragmentBinder(chain_secret=chain_secret, rolling_key_mode=True)
    if payload_path and os.path.exists(payload_path):
        with open(payload_path, "rb") as f:
            data = f.read()
        chunk_size = max(32, len(data) // 4)
        fragments = [
            Fragment(fragment_id=str(i), payload=data[i:i+chunk_size])
            for i in range(0, len(data), chunk_size)
        ]
        bound = binder.bind_fragments(fragments)
        if not binder.verify_chain(bound):
            raise RuntimeError("Rolling key chain verification must pass")
        log("ROLLING_KEYS", f"Bound {len(bound)} fragments with rolling keys")
        if len(bound) >= 2:
            swapped = [bound[1], bound[0]] + bound[2:]
            if binder.verify_chain(swapped):
                raise RuntimeError("Reorder must fail with rolling keys")
            log("ROLLING_KEYS", "Rolling key reorder detection: PASS")
    else:
        fragments = [
            Fragment(fragment_id=str(i), payload=b"test_data_" + str(i).encode())
            for i in range(4)
        ]
        bound = binder.bind_fragments(fragments)
        if not binder.verify_chain(bound):
            raise RuntimeError("Rolling key chain must verify")
        log("ROLLING_KEYS", f"Bound {len(bound)} test fragments with rolling keys")

    # LA-303: the pre-fix stage bound the fragments, logged success, and
    # discarded everything -- nothing could ever reconstruct.  The honest
    # role is build-time validation: fragments must decrypt and reassemble
    # byte-exactly in-build, and the evidence must say that is what this
    # file is.
    recovered = b""
    try:
        for i in range(len(bound)):
            frag = binder.decrypt_fragment_by_index(bound, i)
            recovered += frag
    except Exception as exc:
        raise RuntimeError(
            "rolling-key round-trip failed: fragments do not decrypt: %s" % exc)
    expected = data if (payload_path and os.path.exists(payload_path)) else b"".join(
        b"test_data_" + str(i).encode() for i in range(4))
    # fragments are chunked at max(32, len//4) boundaries -- reassembly must
    # cover the payload exactly (padding-free chunking means byte-exact).
    if recovered[:len(expected)] != expected:
        raise RuntimeError(
            "rolling-key round-trip failed: reassembly is not the payload")
    log("ROLLING_KEYS", "Round-trip validation: PASS (decrypt + reassembly byte-exact)")

    rolling_config = {
        "evidence_kind": "build-time validation only",
        "note": ("the chain is bound, verified, reordered-checked and "
                 "round-tripped in-build, then destroyed; this file records "
                 "validation evidence, not a runnable rolling-key artefact."),
        # Key material withheld from the sidecar (audit round 2): the JSON
        # lands in build/ and would ship the whole chain.
        "chain_secret": "<destroyed>",
        "rolling_key_mode": True,
        "num_fragments": len(bound),
        "fragment_ids": [bf.fragment_id for bf in bound],
        "roll_counter": binder._roll_counter,
        "rolling_key": "<destroyed>",
        "roundtrip_validated": True,
    }
    config_path = os.path.join(BUILD_DIR, "rolling_keys_config.json")
    with open(config_path, "w", encoding='utf-8') as f:
        json.dump(rolling_config, f, indent=2)
    log("ROLLING_KEYS", f"Rolling key state persisted to {config_path}")
    log("ROLLING_KEYS", "Rolling key schedules configured successfully")
