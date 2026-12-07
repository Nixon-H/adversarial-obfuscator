"""
stage30_micro_fragment.py

Purpose:
Splits code into small encrypted fragments (Item 50) using
MicroFragmentExecutor.  Each fragment is independently encrypted
with a master key, and the fragments are reassembled at runtime.

Architectural Role:
Post-obfuscation fragment phase — produces micro-fragment config for runtime.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, secrets, ..common, scripts.fragment.micro_fragment

Security Relevance:
Micro-fragmentation splits code below the function level, making
reassembly without the runtime key infeasible.
"""

import json
import os
import secrets

from ..common import log, atomic_write, BUILD_DIR


def stage_micro_fragment(code: str, opts) -> dict:
    """
    Fragment the source code into encrypted micro-fragments.

    Args:
        code: source code string to fragment
        opts: argparse.Namespace with micro_fragment_size

    Returns:
        dict with master_key, fragment_size, total_fragments, enabled
    """
    log("MICRO_FRAGMENT", "Running micro-fragment phase (Item 50)...")
    try:
        from scripts.fragment.micro_fragment import MicroFragmentExecutor
        micro_frag_key = secrets.token_bytes(32)
        fragment_size = getattr(opts, "micro_fragment_size", 64)
        executor = MicroFragmentExecutor(
            master_key=micro_frag_key,
            fragment_size=fragment_size,
        )
        executor.fragment_code(code)
        # LA-285: the pre-fix stage discarded the fragments and key while
        # reporting the feature enabled -- nothing consumable survived.
        # No runtime ships for this mechanism, so the honest role of the
        # stage is build-time validation: the fragments must decrypt back
        # to the exact input in order, or the machinery is noise.
        from scripts.fragment.micro_fragment import _derive_sequence_key, _xor_encrypt
        reconstructed = b""
        for frag in executor.fragments:
            if not executor.verify_fragment(frag):
                raise RuntimeError(
                    "micro-fragment authentication failed during build validation")
            key = _derive_sequence_key(executor.master_key, frag.index)
            reconstructed += _xor_encrypt(frag.encrypted, key)
        if reconstructed != code.encode("utf-8"):
            raise RuntimeError(
                "micro-fragment round-trip failed: fragments do not "
                "decrypt back to the input source")
        log("MICRO_FRAGMENT", "Round-trip validation: PASS (source reconstructed)")
        mf_config = {
            # master_key withheld from the sidecar (audit round 2).
            # LA-285: the key is destroyed in-build; this file records
            # build-time validation evidence, not a runnable artifact.
            "evidence_kind": "build-time validation only",
            "master_key": "<destroyed>",
            "fragment_size": fragment_size,
            "total_fragments": len(executor.fragments),
            "roundtrip_validated": True,
            "fragment_authentication": "HMAC-SHA256 over position/length/ciphertext",
            "forward_secrecy": False,
            "key_boundary": "one persistent master key can derive every fragment key",
            "enabled": True,
        }
        mf_config_path = os.path.join(BUILD_DIR, "micro_fragment_config.json")
        atomic_write(mf_config_path, json.dumps(mf_config, indent=2))
        log("MICRO_FRAGMENT", f"Code split into {len(executor.fragments)} fragments")
        return mf_config
    except Exception as e:
        log("ERROR", f"Micro-fragment phase failed: {e}")
        raise
