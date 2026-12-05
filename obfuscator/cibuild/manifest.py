"""Compatibility manifest schema and environment matching for native binaries.

A manifest describes ONE built native extension: what platform/architecture/
ABI it was built for, from which source commit, with which toolchain, and how
to verify it. Selection NEVER trusts filenames alone: the manifest is the
compatibility contract, and every field that affects loadability is matched
explicitly.

Hard technical constraints encoded here (do not relax without evidence):

- Cython compiles version-specific CPython extensions by default: a cp311
  extension does not import into cp313. ``abi_tag`` is therefore an exact
  match key unless the binary was built with the limited API (stable ABI),
  which this project does not currently do.
- Linux glibc is forward-compatible only: a binary linked against glibc 2.35
  loads on 2.35+, not on 2.34. ``libc`` records the build libc flavor/version;
  matching is conservative (exact flavor required, glibc floor compared).
- macOS deployment target is a floor, same rule.
- Windows ARM64/x86_64 are mutually incompatible; there is no universal
  Windows binary.
"""
import hashlib
import json
import platform
import re
import sys

SCHEMA_VERSION = 1

#: OS keys used in manifests and blob dictionaries. These deliberately match
#: the loader's existing NATIVE_BLOBS keys so integration stays compatible.
OS_KEYS = ("linux", "windows", "darwin", "android")

#: Runner-label → (os, arch) knowledge: which GitHub/GitLab runners produce
#: which native targets WITHOUT cross-compilation. Anything not listed here
#: is cross-compilation and must be recorded as such in the manifest.
NATIVE_RUNNERS = {
    "ubuntu-latest": ("linux", "x86_64"),
    "ubuntu-24.04": ("linux", "x86_64"),
    "ubuntu-22.04": ("linux", "x86_64"),
    "ubuntu-24.04-arm": ("linux", "arm64"),
    "windows-latest": ("windows", "x86_64"),
    "windows-2022": ("windows", "x86_64"),
    "windows-11-arm": ("windows", "arm64"),
    "macos-latest": ("darwin", "arm64"),     # Apple Silicon since macos-14
    "macos-14": ("darwin", "arm64"),
    "macos-15": ("darwin", "arm64"),
    "macos-13": ("darwin", "x86_64"),        # last Intel runner
}

EXT_BY_OS = {"linux": ".so", "android": ".so", "windows": ".pyd", "darwin": ".so"}


def abi_tag(version_info=None):
    """CPython ABI tag for an interpreter, e.g. 'cp313'."""
    vi = version_info or sys.version_info
    return "cp%d%d" % (vi.major, vi.minor)


def current_os():
    s = platform.system().lower()
    if s.startswith("linux"):
        # Android python reports linux too; distinguish loosely.
        if hasattr(sys, "getandroidapilevel"):
            return "android"
        return "linux"
    if s == "darwin":
        return "darwin"
    if s.startswith(("windows", "msys", "cygwin")):
        return "windows"
    return s


def normalize_arch(machine=None):
    """Canonical architecture names; everything else passes through lowered."""
    m = (machine or platform.machine()).lower()
    return {
        "x86_64": "x86_64", "amd64": "x86_64",
        "aarch64": "arm64", "arm64": "arm64",
        "i386": "x86", "i686": "x86", "x86": "x86",
    }.get(m, m)


def glibc_version():
    """Build-host glibc version tuple, or None for non-glibc systems."""
    try:
        v = platform.libc_ver()
        if v[0] == "glibc" and v[1]:
            parts = v[1].split(".")
            return (int(parts[0]), int(parts[1]))
    except Exception:
        pass
    return None


def macos_version():
    """Build-host macOS version tuple, or None for non-macOS systems."""
    try:
        ver = platform.mac_ver()[0]
        if ver:
            parts = ver.split(".")
            return tuple(int(p) for p in parts[:2] if p.isdigit()) or None
    except Exception:
        pass
    return None


def environment_fingerprint():
    """The load-time environment description a manifest is matched against."""
    return {
        "os": current_os(),
        "arch": normalize_arch(),
        "python_impl": platform.python_implementation().lower(),
        "abi_tag": abi_tag(),
        "libc": ("glibc", glibc_version()) if current_os() == "linux" else None,
        "macos_version": macos_version() if current_os() == "macos" else None,
    }


def make_manifest(os_key, arch, abi, filename, sha256_hex, size,
                  source_commit, build_id, builder,
                  python_impl="cpython", python_version=None,
                  cython_version=None, compiler=None, libc=None,
                  macos_target=None, cross_compiled=False,
                  runner=None, extra_tags=None):
    """Construct a manifest dict with every required field present."""
    if os_key not in OS_KEYS:
        raise ValueError("unknown os key: %r" % (os_key,))
    m = {
        "schema": SCHEMA_VERSION,
        "os": os_key,
        "arch": normalize_arch(arch),
        "python_impl": python_impl,
        "abi_tag": abi,
        "python_version": python_version,
        "filename": filename,
        "sha256": sha256_hex.lower(),
        "size": int(size),
        "source_commit": source_commit,
        "build_id": build_id,
        "builder": builder,
        "cython_version": cython_version,
        "compiler": compiler,
        "libc": list(libc) if libc else None,
        "macos_target": macos_target,
        "cross_compiled": bool(cross_compiled),
        "runner": runner,
        "tags": sorted(set(extra_tags or [])),
    }
    return m


def manifest_key(m):
    """The selection tuple: everything that decides loadability."""
    return (m["os"], m["arch"], m["python_impl"], m["abi_tag"])


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_integrity(manifest, path):
    """Verify a binary file against its manifest checksum/size.

    Returns a list of problems (empty = pass). Checksum mismatch is the
    artifact-substitution control for the download path; it is necessary but
    NOT sufficient for trust (see docs: provenance verification is separate).
    """
    problems = []
    try:
        import os as _os
        size = _os.path.getsize(path)
        if size != manifest["size"]:
            problems.append("size mismatch: manifest %d, file %d"
                            % (manifest["size"], size))
        digest = sha256_file(path)
        if digest != manifest["sha256"]:
            problems.append("sha256 mismatch: manifest %s, file %s"
                            % (manifest["sha256"], digest))
    except OSError as e:
        problems.append("unreadable: %s" % e)
    return problems


def compatibility_problems(manifest, env=None):
    """Match a manifest against a load environment (default: this machine).

    Returns a list of human-readable mismatches; empty list means compatible.
    Conservative by design: unknown/missing libc on either side is a mismatch
    on linux, because guessing wrong bricks the customer's artifact.
    """
    env = env or environment_fingerprint()
    problems = []
    if manifest.get("schema") != SCHEMA_VERSION:
        problems.append("manifest schema %r unsupported" % manifest.get("schema"))
        return problems
    if manifest["os"] != env["os"]:
        problems.append("os: binary %s, host %s" % (manifest["os"], env["os"]))
    if manifest["arch"] != env["arch"]:
        problems.append("arch: binary %s, host %s" % (manifest["arch"], env["arch"]))
    if manifest["python_impl"] != env["python_impl"]:
        problems.append("python impl: binary %s, host %s"
                        % (manifest["python_impl"], env["python_impl"]))
    if manifest["abi_tag"] != env["abi_tag"]:
        problems.append("abi: binary %s, host %s"
                        % (manifest["abi_tag"], env["abi_tag"]))
    if env["os"] == "linux":
        ml = manifest.get("libc")
        el = env.get("libc")
        if not ml or not el:
            problems.append("libc: unknown on one side (binary %r, host %r)"
                            % (ml, el))
        elif ml[0] != el[0]:
            problems.append("libc flavor: binary %s, host %s" % (ml[0], el[0]))
        elif tuple(ml[1] or (0, 0)) > tuple(el[1] or (0, 0)):
            problems.append("glibc floor: binary needs %s, host has %s"
                            % (ml[1], el[1]))
    if env["os"] == "macos":
        # Line audit LA-147: the module documents macOS deployment target
        # as a floor under the same rule as glibc, and manifests carry
        # macos_target — but nothing enforced it, so a binary built for a
        # newer target could be selected on an older host and fail to
        # load. Same conservative shape as libc: unknown on either side
        # is a mismatch, because guessing wrong bricks the artifact.
        mt = manifest.get("macos_target")
        hv = env.get("macos_version")
        if not mt or not hv:
            problems.append("macos target: unknown on one side (binary %r, host %r)"
                            % (mt, hv))
        else:
            def _vtuple(v):
                if isinstance(v, str):
                    return tuple(int(p) for p in v.split(".")[:2] if p.isdigit())
                return tuple(v)
            if _vtuple(mt) > _vtuple(hv):
                problems.append("macos floor: binary needs %s, host has %s"
                                % (_vtuple(mt), _vtuple(hv)))
    return problems


def is_compatible(manifest, env=None):
    return not compatibility_problems(manifest, env)


def dump_manifest(manifest):
    return json.dumps(manifest, sort_keys=True, indent=1)


def load_manifest(text):
    m = json.loads(text)
    required = ("schema", "os", "arch", "python_impl", "abi_tag", "filename",
                "sha256", "size", "source_commit", "build_id", "builder")
    missing = [k for k in required if k not in m]
    if missing:
        raise ValueError("manifest missing fields: %s" % ", ".join(missing))
    if not re.fullmatch(r"[0-9a-f]{64}", m["sha256"]):
        raise ValueError("manifest sha256 malformed")
    return m
