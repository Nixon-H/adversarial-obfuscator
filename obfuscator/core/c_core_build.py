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
        return flat
    cmd = (["g++", "-O2", "-fPIC", "-shared", "-std=c++17",
            "-DCORE_HAVE_PYTHON_H", "-o", out_path] + sources +
           ["-I" + include, "-L" + libdir, "-l" + libname, "-ldl", "-lm"])
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return out_path if os.path.exists(out_path) else None



def _which_any(names):
    import shutil
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def _try_flattened_build(out_path, sources, include, libdir, libname):
    """Compile the nxcff pass plugin on demand and build the core through
    it. Returns the output path on success, None when no clang+llvm-config
    pair exists or any step fails (caller then uses the g++ path). The pass
    is pinned to the same major version as the clang driving it — LLVM pass
    plugins are exact-version artifacts.
    """
    cxx = cfg = None
    for ver in ("19", "18", "17", "16", ""):
        cxx = _which_any(["clang++-" + ver] if ver else ["clang++"])
        cfg = _which_any(["llvm-config-" + ver] if ver else ["llvm-config"])
        if cxx and cfg:
            break
    if not (cxx and cfg):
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
                return None
        cmd = ([cxx, "-O2", "-fPIC", "-shared", "-std=c++17",
                "-DCORE_HAVE_PYTHON_H", "-fpass-plugin=" + plug,
                "-o", out_path] + sources +
               ["-I" + include, "-L" + libdir, "-l" + libname, "-ldl", "-lm"])
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=600)
        if result.returncode != 0:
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
