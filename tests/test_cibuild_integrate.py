"""Pipeline integration: cache->blob bridging, precedence, taxonomy."""
import base64
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pytest

from obfuscator.cibuild import cache as cache_mod
from obfuscator.cibuild.integrate import merge_into_native_blobs
from obfuscator.cibuild.manifest import make_manifest, sha256_file, environment_fingerprint
from obfuscator.cibuild.selection import NativeUnavailable


def _store(tmp_path, root, name, content, os_key=None, payload_sha=None, verified=True):
    p = tmp_path / name
    p.write_bytes(content)
    env = environment_fingerprint()
    m = make_manifest(os_key=os_key or env["os"], arch=env["arch"],
                      abi=env["abi_tag"], filename=name,
                      sha256_hex=sha256_file(str(p)), size=len(content),
                      source_commit="c" * 40, build_id="1", builder="t",
                      libc=(("glibc", list(env["libc"][1])) if env["os"] == "linux" and env["libc"] else None),
                      extra_tags=["import-verified"] if verified else [])
    m["payload_sha256"] = payload_sha or "z" * 64
    cache_mod.store(root, str(p), m, {"provider": "t"})
    return m


def test_local_blobs_win_over_cache(tmp_path):
    root = str(tmp_path / "cache")
    _store(tmp_path, root, "x.so", b"\x7fELFcached")
    existing = {"linux": base64.b64encode(b"local-wins").decode()}
    out, notes = merge_into_native_blobs(existing, ["linux"], cache_root=root)
    assert base64.b64decode(out["linux"]) == b"local-wins"


def test_missing_target_raises_actionable(tmp_path):
    root = str(tmp_path / "cache")
    with pytest.raises(NativeUnavailable) as exc:
        merge_into_native_blobs({}, ["linux"], cache_root=root)
    assert "ci trigger" in str(exc.value)


def test_unverified_entries_not_used_for_foreign(tmp_path):
    root = str(tmp_path / "cache")
    env = environment_fingerprint()
    _store(tmp_path, root, "x.so", b"\x7fELFentry", os_key=env["os"],
           payload_sha="z" * 64, verified=False)
    with pytest.raises(NativeUnavailable):
        merge_into_native_blobs({}, [env["os"]], payload_sha256="z" * 64,
                                cache_root=root)


def test_verified_entry_fills_blob(tmp_path):
    root = str(tmp_path / "cache")
    env = environment_fingerprint()
    content = b"\x7fELFverified-bytes"
    _store(tmp_path, root, "x.so", content, os_key=env["os"], payload_sha="z" * 64)
    out, notes = merge_into_native_blobs({}, [env["os"]], payload_sha256="z" * 64,
                                         cache_root=root)
    assert base64.b64decode(out[env["os"]]) == content
    assert any("cache" in n for n in notes)
