"""Regression pins: AEAD stub compile must be host-portable.

The 2026-12-12 windows shard failure (`gcc -nostdlib -static -pie` rejecting
the ELF linker script under MinGW) was the second domino of the same class as
the llvmgen two-step assembler failure: the pipeline deliberately targets an
x86-64 Linux ELF *container* because objcopy extracts raw machine-code bytes
from it -- the ELF never executes on the build host.  Host-native toolchains
on Windows (PE) and macOS (Mach-O) cannot produce that container; clang and
ld.lld are cross-compilers by design and can.

Pins:
  1. the pure toolchain-selection logic for every host shape,
  2. the clang-cross compile path end-to-end on the real toolchain,
  3. fail-closed behaviour when neither toolchain exists.
"""
import shutil

import pytest

from encrypt import stub as stubmod


def _which_factory(mapping):
    real_which = shutil.which

    def fake(name):
        if name in mapping:
            return mapping[name]
        return real_which(name)

    return fake


def test_selection_prefers_gnu_on_linux():
    use_gnu, *_ = stubmod._select_stub_toolchain(
        platform="linux", which=_which_factory({}))
    assert use_gnu


def test_selection_rejects_mingw_gcc_on_windows():
    # a MinGW gcc present on PATH must NOT be picked: it targets PE and
    # cannot consume the ELF linker script (the original lane failure).
    which = _which_factory({
        "gcc": "C:/mingw/bin/gcc.exe", "objcopy": "C:/mingw/bin/objcopy.exe",
    })
    use_gnu, clang, lld, llvm_objcopy = stubmod._select_stub_toolchain(
        platform="win32", which=which)
    assert not use_gnu
    if shutil.which("clang"):
        assert clang is not None


def test_selection_rejects_macos_gcc_shim():
    # macOS `gcc` is clang in Mach-O disguise; platform gate must skip it.
    use_gnu, *_ = stubmod._select_stub_toolchain(
        platform="darwin", which=_which_factory({"gcc": "/usr/bin/gcc"}))
    assert not use_gnu


def test_selection_absent_everything():
    use_gnu, clang, lld, llvm_objcopy = stubmod._select_stub_toolchain(
        platform="win32",
        which=_which_factory({
            "gcc": None, "objcopy": None, "clang": None,
            "ld.lld": None, "llvm-objcopy": None,
        }),
    )
    assert not use_gnu and clang is None and lld is None and llvm_objcopy is None


@pytest.mark.skipif(
    not (
        shutil.which("clang")
        and shutil.which("ld.lld")
        and shutil.which("llvm-objcopy")
    ),
    reason="LLVM cross toolchain not present",
)
def test_clang_cross_compile_end_to_end(tmp_path, monkeypatch):
    # force the cross path on this host regardless of platform: the honest
    # integration test of what windows/mac lanes execute.
    monkeypatch.setattr(
        stubmod, "_select_stub_toolchain",
        lambda: (False, shutil.which("clang"), shutil.which("ld.lld"),
                 shutil.which("llvm-objcopy")),
    )
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    stubmod._compile_aead_template.cache_clear()
    blob, header_off = stubmod._compile_aead_template(256, 12, 64)
    assert blob and header_off >= 0
    # x86-64 prologue bytes of the decryptor entry, empirically common to
    # gcc and clang output: `lea rdi, [rip-7]` opens the stub.
    assert blob[:4] == bytes.fromhex("488d3df9"), blob[:16].hex()


def test_missing_toolchain_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(
        stubmod, "_select_stub_toolchain", lambda: (False, None, None, None))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    stubmod._compile_aead_template.cache_clear()
    with pytest.raises(SystemExit):
        stubmod._compile_aead_template(320, 12, 64)
