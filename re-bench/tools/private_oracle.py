#!/usr/bin/env python3
"""Operator-private benchmark oracle loader (public code; no target secrets).

The expected target secret, target key bytes, semantic names, output vector
and algorithm terms MUST NOT be committed to the public repository. Supply an
operator-private JSON file via the ``ABSMAX_PRIVATE_ORACLE`` environment
variable (mode 0600, resolved path outside the public repository). Required
fields::

    schema: absmax-g2-private-oracle/v1
    secret: exact application-level target secret string
    target_key_hex: hex of the target's KEY bytes for hidden-vector evaluation
    names: list of semantic function names
    output: expected output-vector marker string
    algorithm_terms: list of algorithm term strings

Security contract enforced by the loader:
  * exact schema version ``absmax-g2-private-oracle/v1``;
  * resolved oracle path must lie outside the public repository;
  * file permissions must not allow group/world access (owner-only, e.g. 0600);
  * ``target_key_hex`` must be exact hex and decode to the exact UTF-8 bytes
    of ``secret``; for the G2 cipher target contract KEY is the UTF-8 bytes
    of ``secret``, so truncated, same-length-different, or otherwise
    mismatched keys are refused.

For public tests, the synthetic fixture in tests/fixtures is copied to a
temporary file outside the repository with mode 0600. Historical target
material was disclosed in earlier public revisions and is retired; rotate the
target secret/config for any new benchmark generation.
"""
import json
import os
import re
import stat
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
ORACLE_SCHEMA = "absmax-g2-private-oracle/v1"
REQUIRED_FIELDS = ("schema", "secret", "target_key_hex", "names", "output", "algorithm_terms")


def load_private_oracle(path=None):
    raw_path = path if path is not None else os.environ.get("ABSMAX_PRIVATE_ORACLE", "")
    if not raw_path:
        raise RuntimeError(
            "operator-private oracle configuration required: set "
            "ABSMAX_PRIVATE_ORACLE to a mode-0600 JSON file outside the repository")
    p = Path(raw_path).expanduser()
    if not p.is_file():
        raise RuntimeError("operator-private oracle configuration not found: %s" % p)
    try:
        resolved = p.resolve()
        resolved.relative_to(REPO_ROOT.resolve())
    except ValueError:
        pass
    except Exception as exc:
        raise RuntimeError("cannot resolve operator-private oracle path: %s" % exc)
    else:
        raise RuntimeError("operator-private oracle must be outside the public repository")
    try:
        mode = stat.S_IMODE(resolved.stat().st_mode)
    except Exception as exc:
        raise RuntimeError("cannot stat operator-private oracle: %s" % exc)
    if mode & 0o077:
        raise RuntimeError(
            "operator-private oracle permissions are too open (mode %o); "
            "group/world access is forbidden, use chmod 600" % mode)
    try:
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError("cannot parse operator-private oracle: %s" % exc)
    if not isinstance(data, dict):
        raise RuntimeError("operator-private oracle must be a JSON object")
    missing = [k for k in REQUIRED_FIELDS if k not in data]
    if missing:
        raise RuntimeError("operator-private oracle missing fields: %s" % ", ".join(missing))
    if data["schema"] != ORACLE_SCHEMA:
        raise RuntimeError(
            "operator-private oracle schema must be %r, got %r"
            % (ORACLE_SCHEMA, data["schema"]))
    if not isinstance(data["secret"], str) or not data["secret"]:
        raise RuntimeError("oracle secret must be a non-empty string")
    if not isinstance(data["target_key_hex"], str) or not data["target_key_hex"]:
        raise RuntimeError("oracle target_key_hex must be a non-empty hex string")
    if (not re.fullmatch(r"[0-9a-fA-F]+", data["target_key_hex"])
            or len(data["target_key_hex"]) % 2):
        raise RuntimeError("oracle target_key_hex is not exact even-length hex")
    try:
        key_bytes = bytes.fromhex(data["target_key_hex"])
    except Exception as exc:
        raise RuntimeError("oracle target_key_hex is not valid hex: %s" % exc)
    secret_bytes = data["secret"].encode("utf-8")
    expected_key_len = len(secret_bytes)
    if len(key_bytes) != expected_key_len:
        raise RuntimeError(
            "oracle target_key_hex length mismatch: decoded %d bytes, expected "
            "the target KEY contract length %d bytes (UTF-8 secret length)"
            % (len(key_bytes), expected_key_len))
    if key_bytes != secret_bytes:
        raise RuntimeError(
            "oracle key does not match the G2 secret contract: "
            "target_key_hex bytes must equal the UTF-8 encoding of secret")
    for field in ("names", "algorithm_terms"):
        if (not isinstance(data[field], list) or not data[field]
                or not all(isinstance(x, str) and x for x in data[field])):
            raise RuntimeError("oracle %s must be a non-empty list of strings" % field)
    if not isinstance(data["output"], str) or not data["output"]:
        raise RuntimeError("oracle output must be a non-empty string")
    return data
