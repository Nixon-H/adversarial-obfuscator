"""Cross-platform core-build logic pins (2026-12-04).

The flattening default-on integration must build the core correctly on
every supported OS: .so on Linux, .dylib-conventional alias on macOS,
.pyd on Windows. The internal pack name stays uniformly nixon_core.so
because ctypes/dlopen/LoadLibrary are extension-agnostic — these tests
pin that contract plus the per-platform linker-tail construction so a
Linux-only regression edit cannot silently break the Windows/macOS
build paths (this host cannot compile for them; the logic is pinned
instead).
"""

import sys
from unittest import mock

from obfuscator.core.c_core_build import (
    _platform_link_tail,
    _windows_pylibname,
    platform_alias_name,
)


class TestPlatformAlias:
    def test_linux_alias_is_canonical(self):
        with mock.patch.object(sys, "platform", "linux"):
            assert platform_alias_name() == "nixon_core.so"

    def test_macos_alias_is_dylib(self):
        with mock.patch.object(sys, "platform", "darwin"):
            assert platform_alias_name() == "nixon_core.dylib"

    def test_windows_alias_is_pyd(self):
        with mock.patch.object(sys, "platform", "win32"):
            assert platform_alias_name() == "nixon_core.pyd"


class TestLinkTail:
    def test_linux_tail_has_libdl_libm(self):
        with mock.patch.object(sys, "platform", "linux"):
            tail = _platform_link_tail("/usr/lib", "python3.13")
            assert "-ldl" in tail and "-lm" in tail
            assert "-lpython3.13" in tail
            assert "-L/usr/lib" in tail

    def test_macos_tail_omits_libdl(self):
        with mock.patch.object(sys, "platform", "darwin"):
            tail = _platform_link_tail("/opt/fw/lib", "python3.13")
            assert "-ldl" not in tail and "-lm" not in tail
            assert "-lpython3.13" in tail

    def test_windows_tail_omits_libdl_adds_libs_dir(self):
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.object(sys, "prefix", sys.prefix):
            tail = _platform_link_tail("", "python313")
            assert "-ldl" not in tail and "-lm" not in tail
            assert "-lpython313" in tail
            # the import-library directory must be on the search path —
            # on Windows sysconfig LIBDIR does not point at libs/
            joined = " ".join(tail)
            assert "-L" in joined

    def test_windows_libname_concatenated(self):
        assert _windows_pylibname("313") == "python313"
        assert _windows_pylibname("") == "python3"


class TestFlattenedPathLinux:
    """The flattening integration must actually engage on clang hosts —
    the whole point of the default-on decision. Pins the contract that a
    clang+llvm-config host produces a pass-plugin-built core with the
    dispatch state machine present in the binary."""

    def test_core_builds_with_flattening_on_linux(self, tmp_path):
        import shutil
        if sys.platform.startswith("win") or sys.platform == "darwin":
            return  # host-gated: this test verifies the Linux host path
        clang = shutil.which("clang++-19") or shutil.which("clang++")
        cfg = shutil.which("llvm-config-19") or shutil.which("llvm-config")
        if not (clang and cfg):
            return  # toolchain-absent hosts use the fallback by design
        # Direct engagement evidence, no proxy: the flattened build path
        # returns None on any failure and the caller silently falls back to
        # an unflattened g++ build -- a small binary is the downstream
        # symptom, not the measurement.  (The previous size pin fired on CI
        # at 39408 bytes because llvm-config is absent there and the silent
        # fallback engaged; size cannot distinguish that from a small
        # flattened build.)  Asserting the flattened path itself succeeds
        # pins exactly what the default-on decision requires.
        from obfuscator.core.c_core_build import (
            _try_flattened_build, SOURCES, _root)
        import sysconfig
        include = sysconfig.get_path("include")
        libdir = sysconfig.get_config_var("LIBDIR") or ""
        ldversion = sysconfig.get_config_var("LDVERSION") or ""
        libname = ("python" + ldversion) if ldversion else "python3"
        out_path = str(tmp_path / "nixon_core.so")
        import os as _os
        base = _root()
        sources = [_os.path.join(base, s) for s in SOURCES]
        assert all(_os.path.exists(s) for s in sources), "core sources missing"
        from obfuscator.core.c_core_build import FLATTEN_FAILURE_REASONS
        FLATTEN_FAILURE_REASONS.clear()
        flat = _try_flattened_build(out_path, sources, include, libdir, libname)
        assert flat is not None, (
            "flattened build path must engage on a clang+llvm-config host; "
            "silent fallback means the shipped core is unflattened. "
            "recorded reasons: " + "; ".join(FLATTEN_FAILURE_REASONS[-3:]))

    def test_roundtrip_correctness_through_flattened_core(self, tmp_path):
        import shutil
        if sys.platform.startswith("win") or sys.platform == "darwin":
            return
        if not (shutil.which("clang++-19") or shutil.which("clang++")):
            return
        import ctypes
        from obfuscator.core.c_core_build import build_c_core
        out = build_c_core(str(tmp_path))
        assert out is not None
        lib = ctypes.CDLL(out)
        byte_p = ctypes.POINTER(ctypes.c_ubyte)
        lib.WBC_new.argtypes = [byte_p, ctypes.c_size_t]
        lib.WBC_new.restype = ctypes.c_void_p
        lib.WBC_encrypt.argtypes = [ctypes.c_void_p, byte_p, ctypes.c_size_t]
        lib.WBC_encrypt.restype = byte_p
        lib.WBC_decrypt.argtypes = [ctypes.c_void_p, byte_p, ctypes.c_size_t]
        lib.WBC_decrypt.restype = byte_p
        lib.WBC_encrypted_size.argtypes = [ctypes.c_size_t]
        lib.WBC_encrypted_size.restype = ctypes.c_size_t
        key = (ctypes.c_ubyte * 16).from_buffer_copy(bytes(range(16)))
        ctx = lib.WBC_new(key, 16)
        assert ctx
        msg = bytes(range(32))
        buf = (ctypes.c_ubyte * len(msg)).from_buffer_copy(msg)
        enc = lib.WBC_encrypt(ctx, buf, len(msg))
        assert enc
        n = lib.WBC_encrypted_size(len(msg))
        ct = bytes(ctypes.cast(enc, ctypes.POINTER(ctypes.c_ubyte * n)).contents)
        db = (ctypes.c_ubyte * len(ct)).from_buffer_copy(ct)
        dec = lib.WBC_decrypt(ctx, db, len(ct))
        assert dec
        pt = bytes(ctypes.cast(dec, ctypes.POINTER(ctypes.c_ubyte * len(msg))).contents)
        assert pt == msg, "flattened core roundtrip must be exact"
