"""AUDIT GAP #33: static HWID fingerprint format.

Canonical static fingerprint: ``HWID:<64 hex chars>`` (case-insensitive,
canonicalized to lowercase) documented in :mod:`obfuscator.hwid_lock`.

- static fp accepted: binds/unbinds via lock_payload/unlock_payload
  (PBKDF2 path unchanged downstream) and the emitted loader embeds it as
  ``_NX_HWID_STATIC`` so inline unlock uses it verbatim.
- wrong static fp refuses (ValueError on unlock / inline unlock).
- dynamic path untouched: opaque ``--hwid`` strings pass through with
  byte-identical PBKDF2 keys; loader with empty/non-static hwid embeds
  ``_NX_HWID_STATIC = ''`` and keeps ``uuid.getnode()`` collection.
"""
import ast
import json
import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script
from obfuscator.hwid_lock import (
    derive_hwid_key,
    is_static_hwid,
    lock_payload,
    normalize_static_hwid,
    unlock_payload,
)

_FP = "HWID:" + "ab12" * 16
_FP_UPPER = "HWID:" + "AB12" * 16
_FP_OTHER = "HWID:" + "cd34" * 16

_SALT = bytes.fromhex("00" * 16)


def _extract_unlock(loader_src):
    """Execute exactly the emitted HWID helper slice, not the loader tail.

    LA-1334: executing everything after ``_NX_HWID_LOCK`` also executed the
    payload bootstrap and every gate that happened to be emitted later.  The
    helper is small and self-contained, so extract its exact emitted AST nodes
    plus the two HWID constants and the two fingerprint helpers it can call.
    Nothing else from the loader enters this process.
    """
    tree = ast.parse(loader_src, filename="<hwid_static_loader>")
    wanted_assigns = {"_NX_HWID_LOCK", "_NX_HWID_STATIC"}
    wanted_funcs = {"_nx_hwid_mac", "_nx_hwid_dynamic", "_nx_hwid_unlock"}
    selected = []
    seen_assigns = set()
    seen_funcs = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if names & wanted_assigns:
                selected.append(node)
                seen_assigns |= names & wanted_assigns
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            selected.append(node)
            seen_funcs.add(node.name)
    assert seen_assigns == wanted_assigns, seen_assigns
    assert seen_funcs == wanted_funcs, seen_funcs
    assert len(selected) == len(wanted_assigns) + len(wanted_funcs), (
        "the narrow HWID extraction pulled unexpected loader nodes")
    module = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(module)
    ns = {"__name__": "hwid_static_test"}
    exec(compile(module, "<hwid_static_unlock>", "exec"), ns)
    assert callable(ns["_nx_hwid_unlock"])
    assert "_nx_fork_guard" not in ns
    return ns["_nx_hwid_unlock"]


def test_static_format_predicate_and_canonicalization():
    assert is_static_hwid(_FP)
    assert is_static_hwid(_FP_UPPER)
    assert not is_static_hwid("")
    assert not is_static_hwid("HWID-1")
    assert not is_static_hwid(format(uuid.getnode(), "x"))
    assert not is_static_hwid("HWID:xyz")
    assert normalize_static_hwid(_FP_UPPER) == _FP
    assert normalize_static_hwid(_FP) == _FP
    # Non-static strings pass through untouched (dynamic path identical).
    assert normalize_static_hwid("HWID-1") == "HWID-1"
    assert normalize_static_hwid("") == ""


def test_malformed_static_prefix_fails_closed():
    for bad in ("HWID:", "HWID:xyz", "HWID:" + "ab" * 16, "HWID:" + "zz" * 32):
        with pytest.raises(ValueError):
            normalize_static_hwid(bad)


def test_static_fp_binds_and_unbinds():
    pack = lock_payload(b"static-secret", _FP)
    # Encrypt-then-MAC pack: the ciphertext carries a keyed HMAC (v2 format).
    assert set(pack) == {"salt", "nonce", "data", "mac", "v"}
    assert unlock_payload(pack, _FP) == b"static-secret"
    # Uppercase form canonicalizes to the same key/material.
    assert unlock_payload(pack, _FP_UPPER) == b"static-secret"
    assert derive_hwid_key(_FP, _SALT) == derive_hwid_key(_FP_UPPER, _SALT)


def test_wrong_static_fp_refuses():
    pack = lock_payload(b"static-secret", _FP)
    with pytest.raises(ValueError):
        unlock_payload(pack, _FP_OTHER)


def test_dynamic_path_untouched():
    k1 = derive_hwid_key("HWID-1", _SALT)
    k2 = derive_hwid_key("HWID-1", _SALT)
    assert k1 == k2
    pack = lock_payload(b"hello world", "HWID-1")
    assert unlock_payload(pack, "HWID-1") == b"hello world"
    with pytest.raises(ValueError):
        unlock_payload(pack, "HWID-2")
    # A static fp never collides with the dynamic namespace.
    assert derive_hwid_key(_FP, _SALT) != derive_hwid_key("HWID-1", _SALT)


def test_loader_embeds_static_and_unlocks_verbatim():
    payload = b"static-loader-payload\x00\x01"
    pack = lock_payload(payload, _FP)
    blob = json.dumps(pack, sort_keys=True).encode("utf-8")
    src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid=_FP, hwid_lock=True,
    )
    assert "_NX_HWID_LOCK = 'ENABLED'" in src
    assert "_NX_HWID_STATIC = '%s'" % (_FP,) in src
    compile(src, "<hwid_static_loader>", "exec")
    ast.parse(src, feature_version=(3, 10))
    unlock = _extract_unlock(src)
    assert unlock(blob) == payload


def test_loader_static_wrong_fp_refuses():
    pack = lock_payload(b"secret", _FP_OTHER)
    blob = json.dumps(pack, sort_keys=True).encode("utf-8")
    src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid=_FP, hwid_lock=True,
    )
    unlock = _extract_unlock(src)
    with pytest.raises(ValueError):
        unlock(blob)


def test_loader_dynamic_keeps_getnode_and_empty_static():
    src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid_lock=True,
    )
    assert "_NX_HWID_STATIC = ''" in src
    # The dynamic path reads sysfs: uuid.getnode() can shell out to
    # ip/ifconfig/arp and returns a random per-process value when that
    # fails, which no build-time fingerprint could match.
    assert "_nx_hwid_mac()" in src
    assert "/sys/class/net/" in src
    assert "getnode()" not in src
    compile(src, "<hwid_dynamic_loader>", "exec")
    ast.parse(src, feature_version=(3, 10))


def test_loader_malformed_static_fails_closed():
    with pytest.raises(ValueError):
        generate_hybrid_loader_script(
            {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
            hwid="HWID:xyz", hwid_lock=True,
        )
