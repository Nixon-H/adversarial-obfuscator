"""Bridge between the build pipeline and the cibuild cache.

The pipeline's blob discovery is `.native_blobs/` next to the source
(obfuscator/core/pipeline.py::find_native_blobs), keyed windows/linux/
darwin with no arch/ABI dimension. This module supplies the missing
dimension: it consults the verified cache for binaries matching the
requested target and the current payload digest, and writes them into the
blob dict the loader generator already understands.

Design rules (goal-mandated):
- never silently change fallback behavior: nothing here runs unless the
  operator passes --native-source cache|ci
- a cached binary is valid only for the exact payload digest it embeds
- foreign-platform binaries come only from cache entries whose CI-side
  manifest carries the import-verified tag (the runner proved the import
  there; we cannot re-prove a Windows .pyd on a Linux host)
- failures raise the selection taxonomy, never silent fallback
"""
import base64
import os

from . import cache as cache_mod
from .manifest import environment_fingerprint
from .selection import NativeUnavailable

OS_KEY_TO_TARGET = {"windows": "windows", "linux": "linux", "darwin": "darwin"}


def resolve_blobs_for_targets(targets, payload_sha256=None, cache_root=None,
                              host_only_verified=True):
    """Return {os_key: binary_path} for the requested os keys, resolved
    from the verified cache. Raises NativeUnavailable listing every target
    that could not be satisfied — the caller decides the policy."""
    root = cache_root or cache_mod.DEFAULT_ROOT
    host = environment_fingerprint()
    found, missing = {}, []
    for os_key in targets:
        # Synthetic target environment: the target OS is explicit; arch/ABI
        # default to the host's, which is the documented v1 assumption —
        # operators overwhelmingly build for same-arch deployment. Cross-arch
        # selection is a selection.select_from_cache(env=...) concern.
        target_env = dict(host)  # full key set — compatibility_problems reads python_impl etc.
        target_env["os"] = os_key
        if os_key != host["os"]:
            target_env["libc"] = None  # libc is meaningless cross-OS
        tags = ["import-verified"] if host_only_verified else None
        entries = cache_mod.find(root, payload_sha256=payload_sha256,
                                 env=target_env, require_tags=tags)
        entries = [(e, m) for e, m in entries if e.exists]
        # RE-VERIFY AT READ TIME (operator-reported gap 2026-12-02): store()
        # hashes once at write time, but find() filters on manifest metadata
        # alone — bytes edited in the cache directory between store and use
        # would have been embedded verbatim into the shipped artifact
        # (TOCTOU cache poisoning). check_integrity re-hashes the on-disk
        # binary against the manifest digest; a mismatch disqualifies the
        # entry, and with no verified candidate left the target lands in
        # `missing` — fail-closed, never silently shipped.
        verified = []
        for e, m in entries:
            from .manifest import check_integrity
            if not check_integrity(m, e.resolve_binary()):
                verified.append((e, m))
        if verified:
            found[os_key] = verified[0][0].resolve_binary()
        else:
            missing.append(os_key)
    return found, missing


def merge_into_native_blobs(native_blobs, targets, payload_sha256=None,
                            cache_root=None):
    """Fill missing os_keys in the pipeline's blob dict (base64 values)
    from the verified cache. Returns (updated_dict, notes). Never
    overwrites a blob the pipeline already has — local explicit artifacts
    win over cache entries (deterministic rule: explicit > cached)."""
    notes = []
    want = [t for t in targets if not (native_blobs or {}).get(t)]
    if not want:
        return native_blobs, ["all requested targets already have local blobs"]
    found, missing = resolve_blobs_for_targets(want, payload_sha256, cache_root)
    out = dict(native_blobs or {})
    for os_key, path in found.items():
        with open(path, "rb") as f:
            out[os_key] = base64.b64encode(f.read()).decode("ascii")
        notes.append("cache: filled %s blob from verified cache (%s)"
                     % (os_key, os.path.basename(path)))
    if missing:
        raise NativeUnavailable(
            "no verified cached native binary for target(s): %s — run "
            "`obfuscator ci trigger` then `obfuscator ci download` first, or "
            "build locally" % ", ".join(missing))
    return out, notes
