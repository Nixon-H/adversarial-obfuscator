#!/usr/bin/env python3
"""Reproducible synthetic public PoC for the F-1 provenance-pin check logic.

This is a synthetic, non-target demonstration of the check-level defect and
remediation discussed in the manuscript:

  * baseline F-1 check: the runtime pin was compared for equality against the
    public key embedded in the artifact. Because that key is public material,
    supplying extracted embedded material satisfied the gate ("self-satisfiable").
  * current check: the runtime pin must be exactly 32 bytes / 64 hex chars and
    SHA-256(pin) must equal the independently embedded commitment.
  * stage-3 key binding: the effective key is XOR-masked with
    SHA-256("nx-release-pin:" || pin_bytes), so a wrong/attacker pin also
    yields a different effective key.

No historical target secret, operator key, or benchmark artifact is used or
modified; all values below are fixed synthetic test constants. This script
demonstrates check/mask logic only, not a full artifact exploit or historical
lane rerun.
"""
import hashlib
import json
import os
import sys
from pathlib import Path


SCHEMA = "absmax-g2-f1-public-poc/v1"
EMBEDDED_PUBLIC_MATERIAL = "5a" * 32       # synthetic stand-in for public embedded key material
INDEPENDENT_PIN = "11" * 32                # synthetic operator pin (32 bytes / 64 hex)
BASE_KEY = bytes(range(32))                # synthetic raw payload key


def legacy_pin_check(supplied_pin: str, embedded_material: str) -> bool:
    """Baseline F-1 check: equality against artifact-embedded public material."""
    return supplied_pin.strip() == embedded_material.strip()


def parse_pin(pin_hex: str) -> bytes:
    pin = str(pin_hex or "")
    if len(pin) != 64 or any(c not in "0123456789abcdefABCDEF" for c in pin):
        raise ValueError("pin must be exactly 64 hex characters / 32 bytes")
    return bytes.fromhex(pin)


def current_pin_check(supplied_pin: str, commitment_hex: str) -> bool:
    """Post-F-1 stage-2 check: independent commitment over parsed pin bytes."""
    try:
        pin_bytes = parse_pin(supplied_pin)
    except ValueError:
        return False
    return hashlib.sha256(pin_bytes).hexdigest() == commitment_hex


def apply_pin_mask(key: bytes, pin_hex: str) -> bytes:
    """Same construction as obfuscator.key_emit.apply_pin_key_mask (stage 3)."""
    if not pin_hex:
        return bytes(key)
    pin_bytes = parse_pin(pin_hex)
    mask = hashlib.sha256(b"nx-release-pin:" + pin_bytes).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(bytes(key)))


def _repository_cross_check(commitment_hex: str) -> dict:
    """Cross-check the synthetic PoC against the actual repository modules.

    The script lives at paper/artifact/f1_public_poc.py in the repository.  It
    imports the real key_emit pin parser/mask and checks that the emitted
    attestation snippet contains the commitment gate, so the public PoC is not
    only a local reimplementation.  When the script is copied outside a
    repository checkout, the cross-check reports unavailable and fails
    all_expected rather than silently claiming integration.
    """
    repo_root = Path(__file__).resolve().parents[2]
    if not (repo_root / "obfuscator" / "key_emit.py").is_file():
        return {"repository_available": False, "all_cross_checks_pass": False}
    root_str = str(repo_root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    from obfuscator.key_emit import apply_pin_key_mask as repo_apply_pin_mask
    from obfuscator.key_emit import parse_release_pin_hex as repo_parse_pin
    from obfuscator.attestation import emit_snippet
    snippet = emit_snippet(pin_required=True, pin_commitment=commitment_hex)
    try:
        compile(snippet, "<emitted_provenance_pin_check>", "exec")
        snippet_compiles = True
    except Exception:
        snippet_compiles = False
    parse_ok = (
        repo_parse_pin(INDEPENDENT_PIN) == parse_pin(INDEPENDENT_PIN)
        and repo_parse_pin("", allow_empty=True) is None
    )
    mask_ok = True
    for key, pin in ((BASE_KEY, INDEPENDENT_PIN),
                     (BASE_KEY, EMBEDDED_PUBLIC_MATERIAL),
                     (BASE_KEY, "22" * 32),
                     (BASE_KEY, "")):
        expected = bytes(key) if not pin else apply_pin_mask(key, pin)
        if repo_apply_pin_mask(key, pin) != expected:
            mask_ok = False
            break
    snippet_gate_ok = (
        "sha256(_nx_prov_pin_b).hexdigest()" in snippet
        and "release commitment" in snippet
        and "bytes.fromhex" in snippet
    )

    def run_gate(pin_required, env_updates):
        """Execute the emitted commitment gate; return failure text or None."""
        saved = {}
        for var in ("NIXON_RELEASE_PIN", "NIXON_PROVENANCE_PUBKEY"):
            if var in os.environ:
                saved[var] = os.environ.pop(var)
        try:
            for var, val in env_updates.items():
                if val is None:
                    os.environ.pop(var, None)
                else:
                    os.environ[var] = val
            gate = emit_snippet(pin_required=pin_required,
                                pin_commitment=commitment_hex)
            ns = {"__name__": "f1_poc_gate"}

            def fail(msg):
                raise RuntimeError(str(msg))

            ns["_nx_self_fail"] = fail
            exec(compile(gate, "<emitted_pin_gate>", "exec"), ns)
            return None
        except RuntimeError as exc:
            return str(exc)
        finally:
            for var in ("NIXON_RELEASE_PIN", "NIXON_PROVENANCE_PUBKEY"):
                os.environ.pop(var, None)
            for var, val in saved.items():
                os.environ[var] = val

    missing_err = run_gate(True, {})
    malformed_err = run_gate(False, {"NIXON_RELEASE_PIN": "zz" * 32})
    wrong_err = run_gate(False, {"NIXON_RELEASE_PIN": "22" * 32})
    correct_err = run_gate(False, {"NIXON_RELEASE_PIN": INDEPENDENT_PIN})
    alias_err = run_gate(False, {"NIXON_PROVENANCE_PUBKEY": INDEPENDENT_PIN})
    gate_execution = {
        "missing_pin_refused": bool(missing_err and "run-time pin missing" in missing_err),
        "malformed_pin_refused": bool(malformed_err and "malformed" in malformed_err),
        "wrong_pin_refused": bool(wrong_err and "release commitment" in wrong_err),
        "correct_pin_accepted": correct_err is None,
        "legacy_alias_accepted_when_preferred_unset": alias_err is None,
    }
    return {
        "repository_available": True,
        "parse_release_pin_hex_matches": parse_ok,
        "apply_pin_key_mask_matches": mask_ok,
        "attestation_snippet_compiles": snippet_compiles,
        "attestation_commitment_gate_present": snippet_gate_ok,
        "emitted_gate_execution": gate_execution,
        "all_cross_checks_pass": bool(
            parse_ok and mask_ok and snippet_compiles and snippet_gate_ok
            and all(gate_execution.values())),
    }


def run_poc() -> dict:
    commitment = hashlib.sha256(parse_pin(INDEPENDENT_PIN)).hexdigest()
    attacker_pin = EMBEDDED_PUBLIC_MATERIAL
    wrong_pin = "22" * 32
    result = {
        "schema": SCHEMA,
        "scope": "Synthetic check-logic PoC; no historical target secret or benchmark artifact used or modified.",
        "synthetic_values_only": True,
        "target_secret_used": False,
        "historical_artifact_modified": False,
        "legacy_check": {
            "extracted_embedded_material_accepted": legacy_pin_check(attacker_pin, EMBEDDED_PUBLIC_MATERIAL),
            "wrong_pin_accepted": legacy_pin_check(wrong_pin, EMBEDDED_PUBLIC_MATERIAL),
        },
        "current_commitment_check": {
            "extracted_embedded_material_accepted": current_pin_check(attacker_pin, commitment),
            "wrong_pin_accepted": current_pin_check(wrong_pin, commitment),
            "malformed_pin_accepted": current_pin_check("zz", commitment),
            "correct_independent_pin_accepted": current_pin_check(INDEPENDENT_PIN, commitment),
        },
        "stage3_pin_mask": {
            "attacker_material_key_equals_correct_pin_key": apply_pin_mask(BASE_KEY, attacker_pin) == apply_pin_mask(BASE_KEY, INDEPENDENT_PIN),
            "wrong_pin_key_equals_correct_pin_key": apply_pin_mask(BASE_KEY, wrong_pin) == apply_pin_mask(BASE_KEY, INDEPENDENT_PIN),
            "correct_pin_key_differs_from_unbound": apply_pin_mask(BASE_KEY, INDEPENDENT_PIN) != BASE_KEY,
            "correct_pin_key_reproducible": apply_pin_mask(BASE_KEY, INDEPENDENT_PIN) == apply_pin_mask(BASE_KEY, INDEPENDENT_PIN),
        },
        "repository_cross_check": _repository_cross_check(commitment),
    }
    result["all_expected"] = (
        result["legacy_check"]["extracted_embedded_material_accepted"] is True
        and result["legacy_check"]["wrong_pin_accepted"] is False
        and result["current_commitment_check"]["extracted_embedded_material_accepted"] is False
        and result["current_commitment_check"]["wrong_pin_accepted"] is False
        and result["current_commitment_check"]["malformed_pin_accepted"] is False
        and result["current_commitment_check"]["correct_independent_pin_accepted"] is True
        and result["stage3_pin_mask"]["attacker_material_key_equals_correct_pin_key"] is False
        and result["stage3_pin_mask"]["wrong_pin_key_equals_correct_pin_key"] is False
        and result["stage3_pin_mask"]["correct_pin_key_differs_from_unbound"] is True
        and result["stage3_pin_mask"]["correct_pin_key_reproducible"] is True
        and result["repository_cross_check"].get("all_cross_checks_pass") is True
    )
    return result


def main() -> int:
    result = run_poc()
    print(json.dumps(result, indent=2))
    return 0 if result["all_expected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
