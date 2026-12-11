"""c_core_build.py

Purpose:
    Build the C core (``nixon_core.so``) that the FHE/ORAM bootstrap
    loads at run time.

Architectural Role:
    The loader loads ``nixon_core.so`` from the directory of its own
    file -- the artifact's directory.  Nothing used to build it there,
    so the loader always fell back to the pure-Python path, where
    ``encrypt_batch``/``dec_batch`` are no-ops: the FHE bootstrap
    verified nothing while the build report counted FHE and ORAM as
    enabled.

    One helper, so both build paths (the loader CLI and the native
    pipeline) put the library where the loader will look for it.

Security Relevance:
    The C backend is the FHE/ORAM bootstrap's real implementation.  The
    pure-Python fallback stays -- a host without a compiler must still
    run the artifact -- but it is a no-op, so the build says which one
    is in play.
"""

from __future__ import annotations

import os
import subprocess
import sysconfig

LIB_NAME = "nixon_core.so"

#: Platform-conventional alias name for the dist/ copy callers ship
#: beside their artifact. The INTERNAL pack name stays ``nixon_core.so``
#: on every platform: ctypes/dlopen/LoadLibrary are extension-agnostic
#: (LoadLibrary loads any PE DLL regardless of suffix; dlopen likewise),
#: so the uniform internal layout is correct everywhere — what differs
#: per platform is the binary FORMAT, not the filename. The alias exists
#: because operators expect platform-conventional naming (.pyd on
#: Windows, .dylib on macOS) when shipping the pair themselves.
def platform_alias_name() -> str:
    import sys as _sys
    if _sys.platform.startswith("win"):
        return "nixon_core.pyd"
    if _sys.platform == "darwin":
        return "nixon_core.dylib"
    return "nixon_core.so"


#: C API families intended for ctypes consumers.  Anything outside these is
#: an implementation detail of the whitebox/FHE/ORAM internals and must not
#: be dynamic-link visible: audit finding 2026-12-10 showed nixon_wb::
#: wb_derive_tables, wb_feistel_block, WB_AES_SBOX and friends exported
#: with full mangled names, locatable -- and worse, callable -- by any
#: reverse engineer regardless of stripping, because strip never touches
#: .dynsym.  New C API exports must extend this list deliberately.
_C_API_EXPORTS = [
    "CompileToMarshal", "FreeMarshalBuffer",
    "FHE_new", "FHE_del", "FHE_encrypt_batch", "FHE_decrypt_batch",
    "FHE_add_batch", "FHE_dec_batch", "FHE_free_array",
    "ORAM_new", "ORAM_del", "ORAM_access",
    "WBC_new", "WBC_del", "WBC_encrypt", "WBC_decrypt",
    "WBC_encrypt_ex", "WBC_decrypt_ex",
    "WBC_encrypted_size", "WBC_decrypted_size", "WBC_free_array",
]


def _export_control_flags(out_dir: str) -> list:
    """Linker flags restricting the dynamic export surface to the C API.

    Linux: a version script with explicit globals and ``local: *`` -- the
    only mechanism that hides symbols already inside .dynsym.  macOS:
    -exported_symbols_list (names need the leading-underscore convention).
    Windows: pyd exports go through .def/dllexport at compile time, which
    this build does not control; the surface there remains a documented
    platform gap rather than a silent false promise.
    """
    import sys as _sys
    if _sys.platform.startswith("win"):
        return []
    try:
        if _sys.platform == "darwin":
            lst = os.path.join(out_dir, ".nxcore-exports.txt")
            with open(lst, "w", encoding="utf-8") as fh:
                fh.write("\n".join("_" + s for s in _C_API_EXPORTS) + "\n")
            return ["-Wl,-exported_symbols_list," + lst]
        ver = os.path.join(out_dir, ".nxcore.ver")
        with open(ver, "w", encoding="utf-8") as fh:
            fh.write("{\n  global:\n")
            for s in _C_API_EXPORTS:
                fh.write("    " + s + ";\n")
            fh.write("  local: *;\n};\n")
        return ["-Wl,--version-script," + ver]
    except OSError:
        return []


def _platform_link_tail(libdir: str, libname: str, out_dir: str = "") -> list:
    """Linker tail for the target platform.

    Linux: libdl/libm are separate; explicit python linkage.
    macOS: libdl/libm live inside libSystem (passing -ldl/-lm is harmless
    but unnecessary); python links the same way when building against a
    framework or posix-layout install.
    Windows: no libdl; the python import library is pythonXY(.lib) under
    <prefix>/libs — sysconfig LIBDIR points there on posix layouts only,
    so the libs dir is derived from the python executable prefix as well.
    """
    import sys as _sys
    if _sys.platform.startswith("win"):
        libs = []
        if libdir:
            libs.append("-L" + libdir)
        # unconditional: a nonexistent -L is harmless at link time, and
        # existence-checking would make cross-build behaviour depend on
        # the build host rather than the target layout (measured as a
        # test-pin failure 2026-12-04).
        libs.append("-L" + os.path.join(_sys.prefix, "libs"))
        libs.append("-l" + libname)
        return libs
    if _sys.platform == "darwin":
        return (["-L" + libdir, "-l" + libname] if libdir
                else ["-l" + libname])
    return ["-L" + libdir, "-l" + libname, "-ldl", "-lm"]


def _windows_pylibname(ldversion: str) -> str:
    """pythonXY import-library base name on Windows: LDVERSION there is
    the concatenated major+minor ('313'), while posix layouts carry
    'python3.13'-style values already prefixed — handled by callers."""
    return "python" + ldversion if ldversion else "python3"


SOURCES = ("native/core.cpp", "native/whitebox_feistel.cpp")

#: The symbols the LOADER looks for.  ``FHE_*`` and ``ORAM_*`` are not
#: implemented in the C sources, so the loader's FHE/ORAM bootstrap
#: always takes its pure-Python fallback -- where encrypt_batch and
#: dec_batch are no-ops.  The build reports which of these are present
#: rather than implying the accelerated backend is in play.
LOADER_SYMBOLS = ("FHE_new", "FHE_encrypt_batch", "FHE_dec_batch",
                   "ORAM_new", "ORAM_access")


def _exported_symbols(path: str) -> set:
    """The dynamic symbols the library exports (best effort)."""
    try:
        import subprocess as _sp
        out = _sp.run(["nm", "-D", "--defined-only", path],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
    except Exception:
        return set()
    names = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] in ("T", "W", "D", "B"):
            names.add(parts[2])
    return names


def _root() -> str:
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _strip_symbols(built_path: str) -> None:
    """Strip the static symbol table from the built core in place.

    Audit finding 2026-12-10: nixon_core.so shipped unstripped -- the
    complete C++ symbol map (FHE_new, CompileToMarshal, and critically
    the whitebox-crypto internals such as nixon_wb::WB_AES_SBOX) was
    readable with plain `nm`, handing a reverse engineer the table
    locations the whitebox construction exists to hide.  --strip-all
    removes .symtab/.strtab but never .dynsym, so every dlopen/ctypes
    export survives; macOS uses strip -x (its strip has no --strip-all
    for dylibs) which likewise keeps the dynamic exports.  Windows has
    no strip semantics for pyd; llvm-strip is attempted when present.
    Failure is silent by design: stripping is hardening, and a missing
    strip binary must not break a build the loader fallback can cover.
    """
    import shutil as _sh
    import subprocess as _sp
    import sys as _sys
    strip = _sh.which("strip") or _sh.which("llvm-strip")
    if not strip or not os.path.exists(built_path):
        return
    try:
        if _sys.platform.startswith("win"):
            flags = ["--strip-all"]
        elif _sys.platform == "darwin":
            flags = ["-x"]
        else:
            flags = ["--strip-all"]
        _sp.run([strip] + flags + [built_path],
                capture_output=True, timeout=120)
    except Exception:
        pass


def _write_platform_alias(built_path: str) -> None:
    """Copy the built library to the platform-conventional alias name in
    the same directory (no-op when the alias IS the canonical name).
    Bytes are identical — the alias exists purely for operator-facing
    naming convention; the internal pack keeps the uniform name because
    ctypes/LoadLibrary/dlopen are extension-agnostic. Failures are
    silent: the canonical artifact is already built, the alias is polish.
    """
    _strip_symbols(built_path)
    try:
        alias = platform_alias_name()
        if alias == LIB_NAME:
            return
        import shutil
        shutil.copyfile(built_path,
                        os.path.join(os.path.dirname(built_path), alias))
    except Exception:
        pass


def build_c_core(output_dir: str, root: str | None = None) -> str | None:
    """Compile the C core into ``output_dir``; return the path, or None.

    None means the library could not be built (no compiler, no
    sources, a build error).  The caller decides what to do about it;
    the loader's pure-Python fallback covers the gap.
    """
    base = root or _root()
    sources = [os.path.join(base, s) for s in SOURCES]
    if not all(os.path.exists(s) for s in sources):
        return None
    try:
        os.makedirs(output_dir, exist_ok=True)
    except OSError:
        return None
    out_path = os.path.join(output_dir, LIB_NAME)
    try:
        include = sysconfig.get_paths()["include"]
    except Exception:
        include = ""
    libdir = sysconfig.get_config_var("LIBDIR") or ""
    ldversion = sysconfig.get_config_var("LDVERSION") or ""
    import sys as _sys
    if _sys.platform.startswith("win"):
        # Windows import libraries are pythonXY.lib — LDVERSION there is
        # the bare concatenation ('313'); posix LDVERSION ('3.13') would
        # produce a wrong name, so use the concatenated form explicitly.
        ldversion = ldversion or "%d%d" % (_sys.version_info[0], _sys.version_info[1])
        libname = _windows_pylibname(ldversion.replace(".", ""))
    else:
        libname = ("python" + ldversion) if ldversion else "python3"
    # CONTROL-FLOW FLATTENING (default-on, no opt-out — operator decision
    # 2026-12-12): when a clang toolchain with matching llvm-config is
    # present, the obfuscation pass plugin is compiled on demand and the
    # core is built with -fpass-plugin, so the shipped binary's control
    # flow is a dispatch state machine rather than the original algorithm.
    # Measured 2026-12-12 on this exact core: correct FHE roundtrips under
    # -O3 -flto, decompilation inflated ~3x with algorithm structure
    # destroyed (state-machine dispatch soup) in Ghidra. g++ cannot load
    # clang passes; the fallback exists because a host without clang must
    # still build, not as a protection opt-out.
    flat = _try_flattened_build(out_path, sources, include, libdir, libname)
    if flat:
        _write_platform_alias(flat)
        return flat
    _pic = [] if _sys.platform.startswith("win") else ["-fPIC"]
    cmd = (["g++", "-O2", "-shared", "-std=c++17"] + _pic +
           ["-DCORE_HAVE_PYTHON_H", "-o", out_path] + sources +
           ["-I" + include] + _platform_link_tail(libdir, libname) +
           _export_control_flags(os.path.dirname(out_path)))
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except Exception:
        return None
    if result.returncode != 0:
        return None
    if os.path.exists(out_path):
        _write_platform_alias(out_path)
        return out_path
    return None



def _which_any(names):
    import shutil
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


FLATTEN_FAILURE_REASONS = []

def _try_flattened_build(out_path, sources, include, libdir, libname,
                         _reasons=None):
    """Compile the nxcff pass plugin on demand and build the core through
    it. Returns the output path on success, None when no clang+llvm-config
    pair exists or any step fails (caller then uses the g++ path). The pass
    is pinned to the same major version as the clang driving it — LLVM pass
    plugins are exact-version artifacts.
    """
    cxx = cfg = None
    def _llvm_major(binary, args):
        try:
            out = subprocess.run([binary] + args, capture_output=True,
                                 text=True, timeout=20)
            import re as _re
            m = _re.search(r"(\d+)\.", out.stdout) or _re.search(
                r"version\s+(\d+)\.", out.stdout)
            return int(m.group(1)) if m else None
        except Exception:
            return None
    cxx = cfg = None
    # Unversioned first: runner images increasingly carry LLVM versions
    # outside the historical 16-19 band (LLVM 23 on the 2026-12 ubuntu
    # images, which this loop never even tried -- the silent-fallback CI
    # red).  Congruence verification below makes probing order safe: a
    # mismatched pair is rejected regardless of where it came from.
    for ver in ("", "23", "22", "21", "20", "19", "18", "17", "16"):
        cxx = _which_any(["clang++-" + ver] if ver else ["clang++"])
        cfg = _which_any(["llvm-config-" + ver] if ver else ["llvm-config"])
        if cxx and cfg:
            # Suffixes are not proof of congruence (CI 2026-12-10): the
            # runner's preinstalled unversioned clang++ can be one major
            # ahead of the apt-installed llvm-config, and a pass plugin is
            # an exact-version artifact -- clang refuses to load a plugin
            # built against a different LLVM major, so the mismatched pair
            # silently produced the unflattened fallback.  Verify the major
            # versions really match before accepting the pair.
            cxx_major = _llvm_major(cxx, ["--version"])
            cfg_major = None
            try:
                vout = subprocess.run([cfg, "--version"], capture_output=True,
                                      text=True, timeout=20).stdout.strip()
                cfg_major = int(vout.split(".")[0])
            except Exception:
                cfg_major = None
            if cxx_major is not None and cfg_major is not None \
                    and cxx_major == cfg_major:
                break
            cxx = cfg = None
    if not (cxx and cfg):
        if _reasons is not None:
            _reasons.append("no congruent clang++/llvm-config pair")
        FLATTEN_FAILURE_REASONS.append("no congruent clang++/llvm-config pair")
        return None
    pass_src = os.path.join(_root(), "native", "obfpass", "nxcff.cc")
    if not os.path.exists(pass_src):
        return None
    plug = os.path.join(os.path.dirname(out_path), ".nxcff-pass.so")
    try:
        flags = subprocess.run([cfg, "--cxxflags", "--ldflags"],
                               capture_output=True, text=True, timeout=60)
        if flags.returncode != 0:
            return None
        lines = flags.stdout.splitlines()
        cxxflags = lines[0].split() if lines else []
        ldflags = lines[1].split() if len(lines) > 1 else []
        if not os.path.exists(plug):
            build = subprocess.run(
                [cxx, "-O2", "-fPIC", "-shared", pass_src, "-o", plug]
                + cxxflags + ldflags,
                capture_output=True, text=True, timeout=300)
            if build.returncode != 0 or not os.path.exists(plug):
                _why = "pass-plugin compile failed rc=%s: %s" % (
                    build.returncode, (build.stderr or "")[-400:])
                if _reasons is not None:
                    _reasons.append(_why)
                FLATTEN_FAILURE_REASONS.append(_why)
                return None
        import sys as _sys
        _pic = [] if _sys.platform.startswith("win") else ["-fPIC"]
        cmd = ([cxx, "-O2", "-shared", "-std=c++17"] + _pic +
               ["-DCORE_HAVE_PYTHON_H", "-fpass-plugin=" + plug,
                "-o", out_path] + sources +
               ["-I" + include] + _platform_link_tail(libdir, libname) +
           _export_control_flags(os.path.dirname(out_path)))
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=600)
        if result.returncode != 0:
            _why = "core compile through pass failed rc=%s: %s" % (
                result.returncode, (result.stderr or "")[-400:])
            if _reasons is not None:
                _reasons.append(_why)
            FLATTEN_FAILURE_REASONS.append(_why)
            return None
        return out_path if os.path.exists(out_path) else None
    except Exception:
        return None


def missing_loader_symbols(path: str) -> list:
    """Which of the loader's symbols the library does NOT export.

    An empty list means the loader's FHE/ORAM backend can be used.
    A non-empty list means the loader will fall back to its
    pure-Python path, where the FHE encrypt/decrypt are no-ops.
    """
    exported = _exported_symbols(path)
    if not exported:
        # nm unavailable or produced no usable symbol table: fail closed.
        # An empty return has the contract meaning "backend is live", so using
        # it for "could not inspect" would falsely report the accelerated
        # backend while the loader may actually fall back to no-op Python.
        return list(LOADER_SYMBOLS)
    return [s for s in LOADER_SYMBOLS if s not in exported]
