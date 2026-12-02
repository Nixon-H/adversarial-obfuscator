"""Local native-binary cache with explicit provenance.

Layout (under the cache root):

    blobs/<sha256-of-binary>/
        payload.bin       — the binary itself
        manifest.json     — compatibility manifest (from the build)
        provenance.json   — where it came from (provider, repo, run, when)

Cache invalidation is explicit and multi-dimensional: a lookup only matches
when EVERY dimension of the request (payload digest, os, arch, abi, libc
floor) is satisfied by the manifest. There is no "close enough" — a wrong
binary bricks the customer artifact, so staleness is always safer than
substitution.
"""
import json
import os
import time

from .manifest import (compatibility_problems, environment_fingerprint,
                       load_manifest, sha256_file)

DEFAULT_ROOT = os.path.join(os.path.expanduser("~"), ".cache",
                            "obfuscator", "native-blobs")


class CacheEntry:
    def __init__(self, root, sha):
        self.dir = os.path.join(root, "blobs", sha)
        self.sha256 = sha
        self.binary_path = os.path.join(self.dir, "payload.bin")
        self.manifest_path = os.path.join(self.dir, "manifest.json")
        self.provenance_path = os.path.join(self.dir, "provenance.json")

    def resolve_binary(self):
        """The cached binary under its importable extension-module name.

        CPython's spec_from_file_location rejects suffixes outside
        EXTENSION_SUFFIXES (measured 2026-12-02: a linux .so cached as
        payload.bin cannot be imported from the cache — the loader refuses
        the suffix before reading the ELF magic). The cache stores
        payload<os-suffix>; resolve whatever the store wrote."""
        import glob as _g
        for pat in ("payload.so", "payload.pyd", "payload.bin"):
            cands = _g.glob(os.path.join(self.dir, pat))
            if cands:
                return cands[0]
        return self.binary_path

    @property
    def exists(self):
        return (os.path.isfile(self.resolve_binary())
                and os.path.isfile(self.manifest_path))

    def manifest(self):
        with open(self.manifest_path) as f:
            return load_manifest(f.read())

    def provenance(self):
        try:
            with open(self.provenance_path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}


def store(root, binary_path, manifest, provenance):
    """Insert a verified binary. Returns the CacheEntry.

    Callers must verify BEFORE storing; this function re-checks integrity as
    a belt-and-braces measure and refuses mismatches rather than caching
    corruption.
    """
    digest = sha256_file(binary_path)
    if digest != manifest.get("sha256"):
        raise ValueError("refusing to cache: sha256 mismatch vs manifest")
    import os as _os
    if _os.path.getsize(binary_path) != manifest.get("size"):
        raise ValueError("refusing to cache: size mismatch vs manifest")
    entry = CacheEntry(root, digest)
    os.makedirs(entry.dir, exist_ok=True)
    # content-addressed: identical binaries share one entry
    from .manifest import EXT_BY_OS
    suffix = EXT_BY_OS.get((manifest or {}).get("os"), ".so")
    store_path = os.path.join(entry.dir, "payload" + suffix)
    if not os.path.isfile(store_path):
        import shutil
        shutil.copyfile(binary_path, store_path)
    entry.binary_path = store_path
    from .manifest import dump_manifest
    with open(entry.manifest_path, "w") as f:
        f.write(dump_manifest(manifest))
    prov = dict(provenance)
    prov["cached_at"] = int(time.time())
    with open(entry.provenance_path, "w") as f:
        json.dump(prov, f, indent=1, sort_keys=True)
    return entry


def _iter_entries(root):
    blobs = os.path.join(root, "blobs")
    if not os.path.isdir(blobs):
        return
    for sha in sorted(os.listdir(blobs)):
        entry = CacheEntry(root, sha)
        if entry.exists:
            yield entry


def find(root, payload_sha256=None, env=None, require_tags=None):
    """All cache entries compatible with the environment and filters.

    Returns list of (entry, manifest) sorted deterministically: non-cross-
    compiled first, then newest build first, then sha for total ordering.
    Compatibility uses the manifest rules — never filenames.
    """
    env = env or environment_fingerprint()
    out = []
    for entry in _iter_entries(root):
        try:
            m = entry.manifest()
        except (OSError, ValueError):
            continue
        if compatibility_problems(m, env):
            continue
        if payload_sha256 and m.get("payload_sha256") != payload_sha256:
            continue
        if require_tags and not set(require_tags) <= set(m.get("tags", [])):
            continue
        out.append((entry, m))
    out.sort(key=lambda em: (bool(em[1].get("cross_compiled")),
                             -(int(em[1].get("build_id") or 0)
                               if str(em[1].get("build_id") or "").isdigit() else 0),
                             em[0].sha256))
    return out


def invalidate(root, sha256):
    """Explicit removal. Returns True when something was removed."""
    entry = CacheEntry(root, sha256)
    if not entry.exists:
        return False
    import shutil
    shutil.rmtree(entry.dir)
    return True
