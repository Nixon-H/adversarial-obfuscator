"""Verified-binary selection and acquisition policies.

The build pipeline must never conflate failure causes — each has a distinct
operator response. The taxonomy is therefore explicit exception types:

    NativeUnavailable      no compatible binary exists anywhere we looked
    NativeIncompatible     binaries exist but none match this environment
    NativeCorrupted        a binary failed integrity/manifest verification
    RemoteBuildUnavailable the CI provider cannot be reached/used
    AuthenticationFailure  credentials missing/insufficient
    CIWorkflowFailure      the remote build itself failed
    ArtifactDownloadError  retrieval failed after a successful build

Policies:
    native-first — use a verified native carrier; Python carrier permitted
                   only when the caller explicitly allows it
    native-only  — require a verified native carrier; fail loudly otherwise
                   (NEVER silently downgrade; this is the whole point)
"""

from . import cache as cache_mod
from .manifest import (compatibility_problems, check_integrity,
                       environment_fingerprint)

POLICY_NATIVE_FIRST = "native-first"
POLICY_NATIVE_ONLY = "native-only"
POLICIES = (POLICY_NATIVE_FIRST, POLICY_NATIVE_ONLY)


class SelectionError(Exception):
    """Base for acquisition failures; subclasses carry the taxonomy."""


class NativeUnavailable(SelectionError):
    pass


class NativeIncompatible(SelectionError):
    def __init__(self, message, mismatches=None):
        super().__init__(message)
        self.mismatches = mismatches or []


class NativeCorrupted(SelectionError):
    pass


class RemoteBuildUnavailable(SelectionError):
    pass


class AuthenticationFailure(SelectionError):
    pass


class CIWorkflowFailure(SelectionError):
    pass


class ArtifactDownloadError(SelectionError):
    pass


class SelectedBinary:
    def __init__(self, binary_path, manifest, provenance, origin):
        self.binary_path = binary_path
        self.manifest = manifest
        self.provenance = provenance
        self.origin = origin      # 'cache' | 'download' | 'local-file'

    def describe(self):
        m = self.manifest
        return ("%s/%s %s from %s (build %s, commit %.10s)"
                % (m["os"], m["arch"], m["abi_tag"], self.origin,
                   m.get("build_id"), m.get("source_commit") or ""))


def select_from_cache(root=None, payload_sha256=None, env=None):
    """Best compatible cached binary, or None. Deterministic ordering comes
    from cache.find; verification is re-checked at selection time — a cache
    entry that no longer verifies is corruption, not a match."""
    root = root or cache_mod.DEFAULT_ROOT
    env = env or environment_fingerprint()
    candidates = cache_mod.find(root, payload_sha256=payload_sha256, env=env)
    corrupted = []
    for entry, m in candidates:
        problems = check_integrity(m, entry.resolve_binary())
        if problems:
            corrupted.append((entry.sha256, problems))
            continue
        return SelectedBinary(entry.resolve_binary(), m, entry.provenance(), "cache")
    if corrupted and not candidates:
        raise NativeCorrupted("cache entries failed integrity: %s" % corrupted)
    if corrupted:
        raise NativeCorrupted(
            "all %d compatible cache entries failed integrity verification"
            % len(corrupted))
    return None


def select_local_file(path, manifest, env=None):
    """Validate an explicitly supplied binary+manifest pair."""
    # Line audit LA-150: the CLI accepts --binary without --manifest, and
    # compatibility_problems then indexes None — a raw TypeError escapes
    # instead of the intended SelectionError-family rejection the command
    # surface is built around. A missing manifest is an operator-input
    # problem, so it is reported in the same vocabulary as every other
    # selection failure.
    if manifest is None:
        raise NativeIncompatible(
            "no manifest supplied: --binary requires --manifest so the "
            "binary's provenance dimensions can be validated")
    env = env or environment_fingerprint()
    problems = compatibility_problems(manifest, env)
    if problems:
        raise NativeIncompatible(
            "supplied binary incompatible: %s" % "; ".join(problems),
            mismatches=problems)
    iproblems = check_integrity(manifest, path)
    if iproblems:
        raise NativeCorrupted("supplied binary failed integrity: %s"
                              % "; ".join(iproblems))
    return SelectedBinary(path, manifest, {}, "local-file")


def acquire(payload_sha256=None, env=None, policy=POLICY_NATIVE_FIRST,
            cache_root=None, allow_python_fallback=False):
    """The build-time acquisition entry point.

    Returns (SelectedBinary|None, python_fallback_permitted, notes).

    native-first: cache hit → use it. Miss → (None, True-or-False per
    allow_python_fallback). The CALLER decides whether the Python carrier is
    acceptable; nothing here silently downgrades.
    native-only: cache hit → use it. Miss → NativeUnavailable, with a
    message that names the exact missing dimensions so the operator knows
    what to build.
    """
    if policy not in POLICIES:
        raise ValueError("unknown policy %r" % policy)
    env = env or environment_fingerprint()
    notes = []
    selected = select_from_cache(cache_root, payload_sha256, env)
    if selected:
        notes.append("selected: " + selected.describe())
        return selected, False, notes
    if policy == POLICY_NATIVE_ONLY:
        raise NativeUnavailable(
            "no verified native binary for os=%(os)s arch=%(arch)s abi=%(abi_tag)s "
            "compatible with this payload — build one remotely "
            "(obfuscator ci trigger) or relax to native-first" % env)
    if not allow_python_fallback:
        notes.append("no native binary; Python carrier not permitted by caller")
        return None, False, notes
    notes.append("no verified native binary; Python carrier explicitly permitted")
    return None, True, notes
