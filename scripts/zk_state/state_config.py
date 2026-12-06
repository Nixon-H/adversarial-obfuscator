"""
state_config.py

Purpose:
Configuration management for ZK state-bound execution. Reads settings
from CLI arguments (--zk-state, --zk-state-config) or a JSON config
file and produces a ZKStateConfig dataclass with appropriate defaults.

Architectural Role:
Bridge between the CLI argument parser and the ZK module. ZKStateConfig
is consumed by the pipeline to determine whether ZK state binding is
active, where to persist state, and how many proofs to cache.

Execution Context:
Called during pipeline initialization by load_config(args). The
config is checked for prerequisites before execution begins.

Dependencies:
- Standard library (os, dataclasses, typing, json)

Security Relevance:
Configuration controls whether ZK proofs are generated and verified.
An attacker who can disable ZK (by not passing --zk-state, or by
editing the config file) can bypass state-bound execution checks.

# Why this approach was chosen:
# Simple dataclass-based config with JSON file support. The CLI
# argument mapping is straightforward: --zk-state enables, the
# optional --zk-state-config points to a JSON file with details.

# Threat addressed:
# ZK state binding prevents execution outside the expected context.
# Disabling it (via config) removes this protection.

# Assumptions:
# - The CLI arguments come from a trusted pipeline (not user-supplied)
# - The config file (if specified) is not attacker-controlled

# Failure consequences:
# - ZK disabled: state-bound functions execute without proof generation
# - Incorrect config file: ZK silently defaults to safe values

Maintenance Notes:
- Security classification: MEASURED (configuration is read from CLI
  arguments with sensible defaults).
- THEORETICAL: runtime configuration changes are not authenticated;
  an attacker who controls the CLI arguments can disable protections.
- check_prerequisites() verifies that hashlib and secrets are
  available (always true in standard Python).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

@dataclass
class ZKStateConfig:
    """Configuration for ZK state-bound execution.

    Attributes:
        enabled: whether ZK state binding is active
        state_file: path to persistent state file (optional)
        require_online: if True, fail when state file is unavailable
        proof_cache_size: maximum number of cached proofs
    """
    enabled: bool = False
    state_file: str = ""
    require_online: bool = False
    proof_cache_size: int = 100


class ZKStateConfigError(ValueError):
    """Raised when ZK state configuration is malformed or unreadable.

    LA-1055/LA-1056: configuration for a security control must FAIL CLOSED.
    Silently swallowing parse/read errors -- or accepting wrongly-typed
    values -- leaves the protection posture undefined while the operator
    believes ZK binding is active, which is exactly the bypass the module
    threat model warns about.
    """


# Bounds for validated values (LA-1056): cache sizes are positive and
# memory-sane; anything else indicates corruption or tampering.
_PROOF_CACHE_MIN = 1
_PROOF_CACHE_MAX = 1_000_000


def _validate_config_data(data: Any, config_path: str) -> dict:
    """Validate the parsed config document against its schema.

    Schema (all keys optional):
        state_file:       non-empty string
        require_online:   boolean
        proof_cache_size: integer in [1, 1_000_000]

    Raises ZKStateConfigError on any violation -- wrong types, negative or
    zero cache sizes, non-object documents.  There is no silent coercion:
    a security configuration that does not say what the operator meant is
    not a configuration at all.
    """
    if not isinstance(data, dict):
        raise ZKStateConfigError(
            f"ZK config {config_path}: document is not a JSON object")
    unknown = set(data) - {"state_file", "require_online", "proof_cache_size"}
    if unknown:
        raise ZKStateConfigError(
            f"ZK config {config_path}: unknown keys {sorted(unknown)} -- "
            "refusing to guess operator intent")
    out = {}
    if "state_file" in data:
        value = data["state_file"]
        if not isinstance(value, str) or not value:
            raise ZKStateConfigError(
                f"ZK config {config_path}: state_file must be a non-empty string")
        out["state_file"] = value
    if "require_online" in data:
        value = data["require_online"]
        if not isinstance(value, bool):
            raise ZKStateConfigError(
                f"ZK config {config_path}: require_online must be a boolean, "
                f"got {type(value).__name__}")
        out["require_online"] = value
    if "proof_cache_size" in data:
        value = data["proof_cache_size"]
        if not isinstance(value, int) or isinstance(value, bool):
            raise ZKStateConfigError(
                f"ZK config {config_path}: proof_cache_size must be an integer, "
                f"got {type(value).__name__}")
        if not (_PROOF_CACHE_MIN <= value <= _PROOF_CACHE_MAX):
            raise ZKStateConfigError(
                f"ZK config {config_path}: proof_cache_size {value} outside "
                f"[{_PROOF_CACHE_MIN}, {_PROOF_CACHE_MAX}]")
        out["proof_cache_size"] = value
    return out


def load_config(args: Any) -> ZKStateConfig:
    """Load ZK state configuration from CLI arguments.

    Args:
        args: argparse namespace or dict-like object with zk_state
              and zk_state_config attributes

    Returns:
        ZKStateConfig with values populated from args (or defaults)

    Raises:
        ZKStateConfigError: the config file is unreadable, malformed, or
        fails schema validation.  LA-1055: the old implementation swallowed
        every exception and fell back to treating the CONFIG path as the
        STATE file -- syntax errors, permission failures, and wrong types
        were indistinguishable and the security posture silently undefined.
        Configuration for a security control fails closed instead.
    """
    if isinstance(args, dict):
        enabled = args.get("zk_state", False)
        config_path = args.get("zk_state_config", "")
    else:
        enabled = getattr(args, "zk_state", False)
        config_path = getattr(args, "zk_state_config", "")

    if not enabled:
        return ZKStateConfig()

    config = ZKStateConfig(enabled=True)

    if config_path:
        import json
        if not os.path.exists(config_path):
            raise ZKStateConfigError(
                f"ZK config {config_path}: file does not exist -- "
                "the operator pointed at a configuration that is not there; "
                "refusing to continue with undefined protection posture")
        try:
            with open(config_path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ZKStateConfigError(
                f"ZK config {config_path}: unreadable or malformed JSON: {exc}"
            ) from exc
        validated = _validate_config_data(data, config_path)
        for key, value in validated.items():
            setattr(config, key, value)

    return config


def check_prerequisites() -> bool:
    """Verify that all prerequisites for ZK state execution are met.

    The sigma protocol uses only standard library modules (hashlib,
    secrets, os, time), so this always returns True.

    Returns:
        True if all dependencies are available
    """
    try:
        import hashlib
        import secrets
        hashlib.sha256(b"test")
        secrets.randbelow(100)
        return True
    except Exception:
        return False
