"""Cache, selection, and acquisition-policy behavior.

These tests pin the safety invariants of the distribution system: cache
correctness across payload/environment dimensions, corruption rejection,
deterministic selection, and the native-first/native-only policy contract.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest

from obfuscator.cibuild import cache as cache_mod
from obfuscator.cibuild import selection
from obfuscator.cibuild.manifest import (make_manifest, sha256_file,
                                         environment_fingerprint)


def _write_binary(tmp_path, name, content):
    p = tmp_path / name
    p.write_bytes(content)
    return str(p)


def _manifest_for(path, payload_sha="p" * 64, abi=None, os_key=None, arch=None):
    env = environment_fingerprint()
    return make_manifest(
        os_key=os_key or env["os"], arch=arch or env["arch"],
        abi=abi or env["abi_tag"], filename=os.path.basename(path),
        sha256_hex=sha256_file(path), size=os.path.getsize(path),
        source_commit="c" * 40, build_id="1", builder="test",
        libc=(("glibc", list(env["libc"][1])) if env["os"] == "linux" and env["libc"] else None),
        extra_tags=["import-verified"]) | {"payload_sha256": payload_sha}


def test_store_and_find_roundtrip(tmp_path):
    root = str(tmp_path / "cache")
    blob = _write_binary(tmp_path, "x.so", b"\x7fELF" + b"a" * 500)
    m = _manifest_for(blob)
    entry = cache_mod.store(root, blob, m, {"provider": "test"})
    assert entry.exists
    found = cache_mod.find(root, payload_sha256="p" * 64)
    assert len(found) == 1
    # wrong payload digest must NOT match — a binary is valid only for the
    # exact payload it was compiled from
    assert cache_mod.find(root, payload_sha256="q" * 64) == []


def test_corruption_refused_at_store(tmp_path):
    root = str(tmp_path / "cache")
    blob = _write_binary(tmp_path, "x.so", b"\x7fELF" + b"a" * 100)
    m = _manifest_for(blob)
    blob2 = _write_binary(tmp_path, "y.so", b"\x7fELF" + b"DIFFERENT" * 10)
    with pytest.raises(ValueError):
        cache_mod.store(root, blob2, m, {})


def test_selection_returns_best_and_rejects_corrupted(tmp_path):
    root = str(tmp_path / "cache")
    blob = _write_binary(tmp_path, "x.so", b"\x7fELF" + bytes(300))
    m = _manifest_for(blob)
    cache_mod.store(root, blob, m, {"provider": "t"})
    sel = selection.select_from_cache(root, payload_sha256="p" * 64)
    assert sel and sel.origin == "cache"
    # corrupt the cached file post-hoc: selection must raise, not return it
    with open(sel.binary_path, "ab") as f:
        f.write(b"tampered")
    with pytest.raises(selection.NativeCorrupted):
        selection.select_from_cache(root, payload_sha256="p" * 64)


def test_native_only_raises_with_actionable_message(tmp_path):
    with pytest.raises(selection.NativeUnavailable) as exc:
        selection.acquire(policy="native-only", cache_root=str(tmp_path))
    msg = str(exc.value)
    assert "os=" in msg and "abi" in msg and "ci trigger" in msg


def test_native_first_never_silently_downgrades(tmp_path):
    sel, fb, notes = selection.acquire(
        policy="native-first", cache_root=str(tmp_path),
        allow_python_fallback=False)
    assert sel is None and fb is False
    sel, fb, notes = selection.acquire(
        policy="native-first", cache_root=str(tmp_path),
        allow_python_fallback=True)
    assert sel is None and fb is True
    assert any("explicitly permitted" in n for n in notes)


def test_local_file_validation(tmp_path):
    blob = _write_binary(tmp_path, "x.so", b"\x7fELF" + bytes(200))
    m = _manifest_for(blob)
    sel = selection.select_local_file(blob, m)
    assert sel.origin == "local-file"
    # wrong abi must be rejected with a mismatch list. cp999 can never be a
    # real interpreter ABI: hardcoding cp310 made the "wrong" tag correct on
    # the py3.10 CI lane, so NativeIncompatible was never raised there
    # (cross-platform failure 2026-12-03).
    bad = dict(m)
    bad["abi_tag"] = "cp999"
    with pytest.raises(selection.NativeIncompatible) as exc:
        selection.select_local_file(blob, bad)
    assert exc.value.mismatches


def test_cache_invalidate(tmp_path):
    root = str(tmp_path / "cache")
    blob = _write_binary(tmp_path, "x.so", b"\x7fELF" + bytes(100))
    m = _manifest_for(blob)
    entry = cache_mod.store(root, blob, m, {})
    assert cache_mod.invalidate(root, entry.sha256) is True
    assert cache_mod.invalidate(root, entry.sha256) is False
