"""Operator-held shards must be part of the hybrid loader's blob key.

The stream-envelope format stopped trivial known-plaintext recovery, but the
key itself was still fully reconstructable from artefact literals.  When an
operator exports ``NX_SEAL_SHARD``/``NX_TABLE_SHARD`` at build time, the same
shard(s) must be present at run time; neither value is embedded in the
artefact.  With no shards exported the legacy unbound derivation is unchanged.
"""
import base64
import hashlib
import marshal
import os
import sys
import zlib

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script
from obfuscator.core.utils import fast_xor_bytes, stream_xor_open
from obfuscator.key_emit import (
    apply_operator_key_mask,
    derive_effective_key,
    parse_operator_shard_hex,
)

_BLANKS = {"windows": "", "linux": "", "darwin": ""}
_RAW_KEY = bytes(range(32))
_BUILD_ID = "operator-key-01"
_SEAL = hashlib.sha256(b"operator-test-seal").hexdigest()
_TABLE = hashlib.sha256(b"operator-test-table").hexdigest()
_PAYLOAD_SRC = "OP_BLOB_RAN = 4242\n"


def _sealed_fallback():
    marshalled = marshal.dumps(compile(_PAYLOAD_SRC, "<op_blob>", "exec"))
    return fast_xor_bytes(zlib.compress(marshalled), _RAW_KEY)


def _loader(**kwargs):
    kwargs.setdefault("build_id", _BUILD_ID)
    # In-process namespace probe: identity/self-check belong to direct runs.
    kwargs.setdefault("identity_gate", False)
    kwargs.setdefault("self_check", False)
    return generate_hybrid_loader_script(
        dict(_BLANKS), _sealed_fallback(), _RAW_KEY.hex(), **kwargs)


def _exec(src, name="op_blob_loader"):
    ns = {"__name__": name}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<%s>" % name, "exec"), ns)
    return ns


def _run_fallback_through_loader_chain(ns):
    ns["_nx_cfi_mark"]("enter")
    ns["_exec_fallback"]()


def _expected(build_id=_BUILD_ID, seal=None, table=None):
    return apply_operator_key_mask(
        derive_effective_key(_RAW_KEY, build_id), seal, table)


def test_operator_mask_is_identity_without_shards(monkeypatch):
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    assert apply_operator_key_mask(_RAW_KEY) == _RAW_KEY


def test_operator_mask_distinguishes_both_and_single_shards():
    both = apply_operator_key_mask(_RAW_KEY, _SEAL, _TABLE)
    seal_only = apply_operator_key_mask(_RAW_KEY, _SEAL, "")
    table_only = apply_operator_key_mask(_RAW_KEY, "", _TABLE)
    swapped = apply_operator_key_mask(_RAW_KEY, _TABLE, _SEAL)
    assert len({both, seal_only, table_only, swapped, _RAW_KEY}) == 5
    # Hex case is canonicalized: both spellings are the same secret.
    assert apply_operator_key_mask(_RAW_KEY, _SEAL.upper(), _TABLE.upper()) == both


def test_operator_shard_empty_semantics_are_explicit():
    assert parse_operator_shard_hex("", allow_empty=True) is None
    assert parse_operator_shard_hex(None, allow_empty=True) is None
    with pytest.raises(ValueError):
        parse_operator_shard_hex("", allow_empty=False)
    with pytest.raises(ValueError):
        parse_operator_shard_hex(None, allow_empty=False)


def test_operator_mask_rejects_malformed_or_low_entropy_shards():
    bad_values = (
        "ab" * 8,             # short
        "ab" * 16,            # 32 hex = 16 bytes (wrong length)
        "ab" * 33,            # 66 hex (wrong length)
        "gg" * 32,            # non-hex
        " " + _SEAL,          # whitespace/padding
        _SEAL + "\n",        # trailing newline
        "0x" + _SEAL[:-2],    # prefix
        "00" * 32,            # all-zero
        "17" * 32,            # single repeated byte
        "abcd" * 16,          # two-byte repeating pattern
    )
    for bad in bad_values:
        with pytest.raises(ValueError):
            apply_operator_key_mask(_RAW_KEY, bad, "")
        with pytest.raises(ValueError):
            apply_operator_key_mask(_RAW_KEY, "", bad)
    # Non-string inputs are refused rather than coerced.
    with pytest.raises(ValueError):
        apply_operator_key_mask(_RAW_KEY, bytes.fromhex(_SEAL), "")


def test_bound_build_runs_with_the_same_operator_shards(monkeypatch):
    monkeypatch.setenv("NX_SEAL_SHARD", _SEAL)
    monkeypatch.setenv("NX_TABLE_SHARD", _TABLE)
    src, _, _ = _loader()
    assert _SEAL not in src and _TABLE not in src
    ns = _exec(src)
    assert ns["BLOB_KEY"] == _expected()
    _run_fallback_through_loader_chain(ns)
    assert ns.get("OP_BLOB_RAN") == 4242


def test_missing_runtime_shard_cannot_decrypt_the_fallback(monkeypatch):
    monkeypatch.setenv("NX_SEAL_SHARD", _SEAL)
    monkeypatch.setenv("NX_TABLE_SHARD", _TABLE)
    src, _, _ = _loader()
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    ns = _exec(src, name="op_blob_missing_shard")
    bound = _expected(seal=_SEAL, table=_TABLE)
    assert ns["BLOB_KEY"] != bound
    ciphertext = base64.b85decode(ns["FALLBACK_BLOB"])
    wrong_plain = ns["_xor_decrypt"](ciphertext, ns["BLOB_KEY"])
    with pytest.raises(zlib.error):
        zlib.decompress(wrong_plain)


def test_native_blob_is_stream_packed_with_the_operator_key(monkeypatch):
    """Native blobs must decrypt with exactly the loader's effective key."""
    monkeypatch.setenv("NX_SEAL_SHARD", _SEAL)
    monkeypatch.setenv("NX_TABLE_SHARD", _TABLE)
    blob = b"\x7fELF" + bytes(range(1, 200))
    blobs = {"windows": "", "linux": base64.b64encode(blob).decode("ascii"), "darwin": ""}
    src, real_blobs, _ = generate_hybrid_loader_script(
        blobs, b"", _RAW_KEY.hex(), build_id=_BUILD_ID)
    assert _SEAL not in src and _TABLE not in src
    packed = base64.b64decode(real_blobs["linux"])
    assert packed[:4] == b"NXS1"
    bound_key = _expected(seal=_SEAL, table=_TABLE)
    assert stream_xor_open(packed, bound_key) == blob
    unbound_key = derive_effective_key(_RAW_KEY, _BUILD_ID)
    assert stream_xor_open(packed, unbound_key) != blob


def test_emitted_loader_validates_runtime_shard_encoding_and_diversity(monkeypatch):
    """Bound loaders refuse malformed/weak runtime shards before key use."""
    monkeypatch.setenv("NX_SEAL_SHARD", _SEAL)
    monkeypatch.setenv("NX_TABLE_SHARD", _TABLE)
    src, _, _ = _loader()
    assert _SEAL not in src and _TABLE not in src
    for bad in ("ab" * 16, "gg" * 32, "00" * 32, " " + _SEAL):
        monkeypatch.setenv("NX_SEAL_SHARD", bad)
        with pytest.raises(ValueError):
            _exec(src, name="op_blob_bad_runtime_shard")
    # Uppercase hex is accepted and canonicalized identically.
    monkeypatch.setenv("NX_SEAL_SHARD", _SEAL.upper())
    monkeypatch.setenv("NX_TABLE_SHARD", _TABLE.upper())
    ns = _exec(src, name="op_blob_uppercase_shards")
    assert ns["BLOB_KEY"] == _expected()
    _run_fallback_through_loader_chain(ns)
    assert ns.get("OP_BLOB_RAN") == 4242


def test_emitted_loader_unsigned_build_ignores_malformed_ambient_shard(monkeypatch):
    """An unbound artifact must not start rejecting unrelated ambient env."""
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    src, _, _ = _loader()
    monkeypatch.setenv("NX_SEAL_SHARD", "not-a-valid-shard")
    ns = _exec(src, name="op_blob_unbound_bad_ambient")
    assert ns["BLOB_KEY"] == derive_effective_key(_RAW_KEY, _BUILD_ID)
    _run_fallback_through_loader_chain(ns)
    assert ns.get("OP_BLOB_RAN") == 4242


def test_unbound_build_keeps_the_legacy_key(monkeypatch):
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    src, _, _ = _loader()
    ns = _exec(src, name="op_blob_unbound")
    assert ns["BLOB_KEY"] == derive_effective_key(_RAW_KEY, _BUILD_ID)
    _run_fallback_through_loader_chain(ns)
    assert ns.get("OP_BLOB_RAN") == 4242


def test_unbound_build_ignores_runtime_operator_shards(monkeypatch):
    """Shards exported for another artefact must not break an unbound one."""
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    src, _, _ = _loader()
    monkeypatch.setenv("NX_SEAL_SHARD", _SEAL)
    monkeypatch.setenv("NX_TABLE_SHARD", _TABLE)
    ns = _exec(src, name="op_blob_unbound_ambient")
    assert ns["BLOB_KEY"] == derive_effective_key(_RAW_KEY, _BUILD_ID)
    _run_fallback_through_loader_chain(ns)
    assert ns.get("OP_BLOB_RAN") == 4242
