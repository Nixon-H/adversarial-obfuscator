#!/usr/bin/env python3
"""Operator-private benchmark oracle loader (public code; no target secrets).

The expected target secret, target key bytes, semantic names, output vector
and algorithm terms MUST NOT be committed to the public repository. Supply an
operator-private JSON file via the ``ABSMAX_PRIVATE_ORACLE`` environment
variable (mode 0600, outside the repo). Required fields::

    schema: absmax-g2-private-oracle/v1
    secret: exact application-level target secret string
    target_key_hex: hex of the target's KEY bytes for hidden-vector evaluation
    names: list of semantic function names
    output: expected output-vector marker string
    algorithm_terms: list of algorithm term strings

For public tests/demos, use tests/fixtures/private_oracle_synthetic.json (a
clearly synthetic key/secret, not the historical target). Historical target
material was disclosed in earlier public revisions and is retired; rotate the
target secret/config for any new benchmark generation.
"""
import json
import os
from pathlib import Path


REQUIRED_FIELDS = ("secret", "target_key_hex", "names", "output", "algorithm_terms")


def load_private_oracle(path=None):
    raw_path = path if path is not None else os.environ.get("ABSMAX_PRIVATE_ORACLE", "")
    if not raw_path:
        raise RuntimeError(
            "operator-private oracle configuration required: set "
            "ABSMAX_PRIVATE_ORACLE to a mode-0600 JSON file outside the repository")
    p = Path(raw_path)
    if not p.is_file():
        raise RuntimeError("operator-private oracle configuration not found: %s" % p)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError("cannot parse operator-private oracle: %s" % exc)
    if not isinstance(data, dict):
        raise RuntimeError("operator-private oracle must be a JSON object")
    missing = [k for k in REQUIRED_FIELDS if k not in data]
    if missing:
        raise RuntimeError("operator-private oracle missing fields: %s" % ", ".join(missing))
    if not isinstance(data["secret"], str) or not data["secret"]:
        raise RuntimeError("oracle secret must be a non-empty string")
    if not isinstance(data["target_key_hex"], str) or not data["target_key_hex"]:
        raise RuntimeError("oracle target_key_hex must be a non-empty hex string")
    try:
        bytes.fromhex(data["target_key_hex"])
    except Exception:
        raise RuntimeError("oracle target_key_hex is not valid hex")
    for field in ("names", "algorithm_terms"):
        if not isinstance(data[field], list) or not all(isinstance(x, str) for x in data[field]):
            raise RuntimeError("oracle %s must be a list of strings" % field)
    if not isinstance(data["output"], str) or not data["output"]:
        raise RuntimeError("oracle output must be a non-empty string")
    return data
