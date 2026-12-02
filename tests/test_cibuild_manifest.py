"""Compatibility manifest schema: construction, validation, matching.

These tests pin the load-safety rules the distribution system depends on:
ABI exactness, arch/os exactness, glibc floor semantics, checksum integrity.
A mistake in any of these ships artifacts that brick on customer machines.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from obfuscator.cibuild import manifest as M


def _base(**kw):
    args = dict(os_key="linux", arch="x86_64", abi="cp313", filename="payload.so",
                sha256_hex="a" * 64, size=1000, source_commit="c0ffee" * 8,
                build_id="run-1", builder="github", python_version="3.13.1",
                cython_version="3.0.12", compiler="gcc 13",
                libc=("glibc", (2, 35)))
    args.update(kw)
    return M.make_manifest(**args)


def _env(**kw):
    e = {"os": "linux", "arch": "x86_64", "python_impl": "cpython",
         "abi_tag": "cp313", "libc": ("glibc", (2, 41))}
    e.update(kw)
    return e


def test_exact_environment_matches():
    assert M.is_compatible(_base(), _env())


def test_wrong_os_rejected():
    problems = M.compatibility_problems(_base(), _env(os="windows"))
    assert any("os:" in p for p in problems)


def test_wrong_arch_rejected():
    problems = M.compatibility_problems(_base(), _env(arch="arm64"))
    assert any("arch:" in p for p in problems)


def test_wrong_abi_rejected():
    """cp311 binary must not load-match a cp313 host: Cython extensions are
    version-specific, and treating them as compatible bricks the artifact."""
    problems = M.compatibility_problems(_base(abi="cp311"), _env())
    assert any("abi:" in p for p in problems)


def test_glibc_floor_rules():
    # binary needs 2.35, host has 2.41 → fine (forward compatible)
    assert M.is_compatible(_base(libc=("glibc", (2, 35))), _env())
    # binary needs 2.41, host has 2.35 → must reject (would not load)
    problems = M.compatibility_problems(_base(libc=("glibc", (2, 41))),
                                        _env(libc=("glibc", (2, 35))))
    assert any("glibc floor" in p for p in problems)


def test_unknown_libc_rejected_on_linux():
    problems = M.compatibility_problems(_base(libc=None), _env())
    assert any("libc" in p for p in problems)


def test_arch_normalization():
    assert M.normalize_arch("AMD64") == "x86_64"
    assert M.normalize_arch("aarch64") == "arm64"
    m = M.make_manifest(os_key="linux", arch="AMD64", abi="cp313",
                        filename="x.so", sha256_hex="b" * 64, size=1,
                        source_commit="x" * 40, build_id="b", builder="github")
    assert m["arch"] == "x86_64"


def test_manifest_roundtrip_and_required_fields():
    m = _base()
    loaded = M.load_manifest(M.dump_manifest(m))
    assert loaded["sha256"] == "a" * 64
    bad = dict(m)
    del bad["abi_tag"]
    import pytest
    with pytest.raises(ValueError):
        M.load_manifest(M.dump_manifest(bad))


def test_integrity_check(tmp_path):
    payload = b"\x7fELF" + bytes(range(256)) * 4
    p = tmp_path / "blob.so"
    p.write_bytes(payload)
    m = _base(sha256_hex=M.sha256_file(str(p)), size=len(payload))
    assert M.check_integrity(m, str(p)) == []
    # corrupted file must fail
    p.write_bytes(payload + b"x")
    assert M.check_integrity(m, str(p))


def test_schema_mismatch_rejected():
    m = dict(_base())
    m["schema"] = 999
    assert M.compatibility_problems(m, _env())


def test_runner_matrix_entries_are_real():
    """The runner table must not claim architectures GitHub does not provide
    natively — a wrong entry silently turns a build into cross-compilation."""
    assert M.NATIVE_RUNNERS["ubuntu-latest"] == ("linux", "x86_64")
    assert M.NATIVE_RUNNERS["windows-latest"] == ("windows", "x86_64")
    # macos-latest is Apple Silicon (arm64) since macos-14; Intel needs macos-13
    assert M.NATIVE_RUNNERS["macos-latest"][1] == "arm64"
    assert M.NATIVE_RUNNERS["macos-13"] == ("darwin", "x86_64")
