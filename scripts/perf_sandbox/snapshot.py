"""
snapshot.py

Purpose:
    Build and police the write-protected copy of the repository that
    measurements run against. A snapshot is a copy of the tracked
    working-tree content for a bounded set of code paths, frozen with
    the write bits cleared, identified by a content digest.

Architectural Role:
    Foundation of the measurement sandbox: everything else in
    scripts/perf_sandbox executes against a snapshot path, never
    against the live checkout.

Dependencies:
    stdlib (hashlib, os, shutil, stat, subprocess); git for tracked
    file enumeration and the revision identifier.

Security Relevance:
    Freezing the tree is what makes "read-only" an enforced property
    rather than a claim: the freeze is verified by attempting a write
    and requiring it to fail, and both the snapshot and the source
    include set are re-digested after a run so any mutation is
    reported as a failed measurement.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# The code paths a measurement needs. Evidence trees (re-bench/, audit/),
# fixtures and documentation are deliberately excluded: they are hundreds
# of megabytes of generated material that no workload reads, and copying
# them would dominate sandbox setup time.
DEFAULT_INCLUDE_PATHS: Tuple[str, ...] = (
    "config",
    "encrypt",
    "examples",
    "irgen",
    "llvmgen",
    "native",
    "obfuscator",
    "scripts",
    "vm",
    "error_codes.json",
    "pytest.ini",
    "shadow_config.py",
)

# Vendored corpora and build leftovers inside the include set.
EXCLUDE_PREFIXES: Tuple[str, ...] = (
    "scripts/transfer/corpus/",
)
EXCLUDE_SUFFIXES: Tuple[str, ...] = (
    ".pyc",
    ".pyo",
    ".so",
    ".o",
)

_DIR_MODE_RO = 0o555
_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
_CHUNK = 1 << 20


class SnapshotError(RuntimeError):
    """A snapshot could not be built, verified, or released."""


class ReadOnlyEnforcementError(SnapshotError):
    """The snapshot is writable, so measurements would not be read-only.

    Raised when the freeze does not actually deny writes -- the normal
    cause is running the sandbox as root, where the write bits are
    advisory. Measuring from a writable tree is refused rather than
    reported as a warning: a benchmark that can rewrite its own inputs
    produces evidence nobody can reproduce.
    """


@dataclass(frozen=True)
class Snapshot:
    """A frozen copy of the measured tree."""

    path: str
    source_root: str
    revision: str
    dirty: bool
    digest: str
    source_digest: str
    tree_digest: str
    file_count: int
    byte_count: int
    include_paths: Tuple[str, ...] = field(default=DEFAULT_INCLUDE_PATHS)

    def as_dict(self) -> Dict[str, object]:
        return {
            "path": self.path,
            "source_root": self.source_root,
            "revision": self.revision,
            "dirty": self.dirty,
            "digest": self.digest,
            "source_digest": self.source_digest,
            "tree_digest": self.tree_digest,
            "file_count": self.file_count,
            "byte_count": self.byte_count,
            "include_paths": list(self.include_paths),
        }


def _git(root: str, *args: str) -> str:
    try:
        out = subprocess.run(
            ("git",) + args, cwd=root, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover - environment
        raise SnapshotError("git %s failed: %s" % (" ".join(args), exc))
    if out.returncode != 0:
        raise SnapshotError(
            "git %s failed (rc=%d): %s" % (" ".join(args), out.returncode, out.stderr.strip()))
    return out.stdout


def revision_of(root: str) -> Tuple[str, bool]:
    """Return (commit id, dirty flag) for the checkout at ``root``."""
    rev = _git(root, "rev-parse", "HEAD").strip()
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    return rev, bool(status.strip())


def _excluded(rel: str) -> bool:
    if any(rel.startswith(prefix) for prefix in EXCLUDE_PREFIXES):
        return True
    return rel.endswith(EXCLUDE_SUFFIXES)


def tracked_files(root: str, include_paths: Sequence[str]) -> List[str]:
    """Tracked, non-excluded files under ``include_paths``, repo-relative.

    Working-tree content is what gets measured, so files deleted in the
    working tree are dropped even though git still tracks them.
    """
    raw = _git(root, "ls-files", "-z", "--", *include_paths)
    rels = sorted({r for r in raw.split("\0") if r})
    out = []
    for rel in rels:
        if _excluded(rel):
            continue
        if not os.path.isfile(os.path.join(root, rel)):
            continue  # deleted or replaced by a directory in the working tree
        out.append(rel)
    return out


def _file_digest(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(_CHUNK)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _manifest_digest(entries: Iterable[Tuple[str, int, str]]) -> str:
    """Digest of (relpath, executable bit, content digest) triples.

    Mode is reduced to the executable bit on purpose: the freeze clears
    write bits, so a full mode comparison would never match between the
    source tree and its snapshot.
    """
    h = hashlib.sha256()
    for rel, is_exec, content in sorted(entries):
        h.update(("%s\0%d\0%s\n" % (rel, is_exec, content)).encode("utf-8"))
    return h.hexdigest()


def digest_paths(root: str, rels: Sequence[str]) -> str:
    """Content digest of ``rels`` resolved against ``root``."""
    entries = []
    for rel in rels:
        full = os.path.join(root, rel)
        try:
            mode = os.stat(full).st_mode
        except OSError as exc:
            raise SnapshotError("missing file during digest: %s (%s)" % (rel, exc))
        entries.append((rel, 1 if mode & stat.S_IXUSR else 0, _file_digest(full)))
    return _manifest_digest(entries)


def _freeze(path: str) -> None:
    """Clear write bits on every file and directory under ``path``.

    Directories are frozen after their contents: a read-only directory
    cannot receive new entries, so the walk is finished bottom-up.
    """
    for base, dirs, files in os.walk(path, topdown=False):
        for name in files:
            full = os.path.join(base, name)
            mode = os.lstat(full).st_mode
            if stat.S_ISLNK(mode):
                continue
            os.chmod(full, stat.S_IMODE(mode) & ~_WRITE_BITS)
        for name in dirs:
            os.chmod(os.path.join(base, name), _DIR_MODE_RO)
    os.chmod(path, _DIR_MODE_RO)


def _thaw(path: str) -> None:
    """Restore owner write permission so the snapshot can be removed."""
    os.chmod(path, 0o755)
    for base, dirs, files in os.walk(path):
        for name in dirs:
            os.chmod(os.path.join(base, name), 0o755)
        for name in files:
            full = os.path.join(base, name)
            mode = os.lstat(full).st_mode
            if stat.S_ISLNK(mode):
                continue
            os.chmod(full, stat.S_IMODE(mode) | stat.S_IWUSR)


def assert_read_only(path: str) -> None:
    """Prove the freeze denies writes; raise ReadOnlyEnforcementError if not.

    Both a new entry in a frozen directory and a rewrite of a frozen
    file are attempted, because the two are denied by different bits.
    """
    probe = os.path.join(path, ".perf_sandbox_write_probe")
    try:
        fd = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        pass
    else:
        os.close(fd)
        os.unlink(probe)
        raise ReadOnlyEnforcementError(
            "snapshot directory %s accepted a new file; measurements would not be "
            "read-only (running as root defeats the freeze)" % path)

    victim = None
    for base, _dirs, files in os.walk(path):
        if files:
            victim = os.path.join(base, files[0])
            break
    if victim is None:
        raise SnapshotError("snapshot %s contains no files" % path)
    try:
        fd = os.open(victim, os.O_WRONLY)
    except OSError:
        return
    os.close(fd)
    raise ReadOnlyEnforcementError(
        "snapshot file %s is writable; measurements would not be read-only "
        "(running as root defeats the freeze)" % victim)


def build_snapshot(root: str, dest: str,
                   include_paths: Optional[Sequence[str]] = None) -> Snapshot:
    """Copy the tracked include set of ``root`` into ``dest`` and freeze it."""
    root = os.path.abspath(root)
    dest = os.path.abspath(dest)
    if os.path.exists(dest) and os.listdir(dest):
        raise SnapshotError("snapshot destination is not empty: %s" % dest)
    includes = tuple(include_paths) if include_paths else DEFAULT_INCLUDE_PATHS

    rels = tracked_files(root, includes)
    if not rels:
        raise SnapshotError("no tracked files matched %s under %s" % (list(includes), root))

    os.makedirs(dest, exist_ok=True)
    entries = []
    byte_count = 0
    for rel in rels:
        src = os.path.join(root, rel)
        dst = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        mode = os.stat(src).st_mode
        is_exec = 1 if mode & stat.S_IXUSR else 0
        if is_exec:
            os.chmod(dst, 0o755)
        entries.append((rel, is_exec, _file_digest(dst)))
        byte_count += os.path.getsize(dst)

    digest = _manifest_digest(entries)
    source_digest = digest_paths(root, rels)
    if digest != source_digest:
        _thaw(dest)
        shutil.rmtree(dest, ignore_errors=True)
        raise SnapshotError(
            "source tree changed while the snapshot was being taken; retry on a quiet tree")

    _precompile(dest)
    tree_digest = digest_paths(dest, _snapshot_rels(dest))
    _freeze(dest)
    assert_read_only(dest)
    revision, dirty = revision_of(root)
    return Snapshot(
        path=dest,
        source_root=root,
        revision=revision,
        dirty=dirty,
        digest=digest,
        source_digest=source_digest,
        tree_digest=tree_digest,
        file_count=len(rels),
        byte_count=byte_count,
        include_paths=includes,
    )


def verify_snapshot(snapshot: Snapshot) -> None:
    """Re-digest the snapshot and the source include set; raise on drift.

    Called after every measured run. A difference means the workload
    wrote into the tree it was measuring, which invalidates the run.
    """
    current = digest_paths(snapshot.path, _snapshot_rels(snapshot.path))
    if current != snapshot.tree_digest:
        raise SnapshotError(
            "snapshot %s changed during measurement (%s -> %s)"
            % (snapshot.path, snapshot.tree_digest[:12], current[:12]))
    source_rels = tracked_files(snapshot.source_root, snapshot.include_paths)
    source_current = digest_paths(snapshot.source_root, source_rels)
    if source_current != snapshot.source_digest:
        raise SnapshotError(
            "source tree %s changed during measurement (%s -> %s)"
            % (snapshot.source_root, snapshot.source_digest[:12], source_current[:12]))


def _precompile(path: str) -> None:
    """Write the bytecode caches into the snapshot before it is frozen.

    A frozen tree cannot be written to, so without this every measured
    run would re-parse and re-compile every module it imports. That cost
    is real but it is the host's, not the code's: it dominated the
    import workload and was the single largest source of disagreement
    between repeats. Compiling once, inside the snapshot, makes every
    run start from the same warm cache regardless of what the operator's
    checkout happened to have cached.
    """
    # -qq and the ignored exit status are deliberate: a module that
    # does not compile under this interpreter is not a sandbox failure
    # (the tree carries deliberately malformed fixtures). Anything a
    # workload actually imports is exercised by the run itself.
    # -I and the empty environment keep the operator's PYTHONOPTIMIZE,
    # PYTHONPYCACHEPREFIX and SOURCE_DATE_EPOCH from producing caches the
    # workloads would not load.
    subprocess.run([sys.executable, "-I", "-m", "compileall", "-qq", "-f", "-j", "0", path],
                   env={}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _snapshot_rels(path: str) -> List[str]:
    rels = []
    for base, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            rels.append(os.path.relpath(os.path.join(base, name), path))
    return rels


def release_snapshot(snapshot_or_path) -> None:
    """Restore write permission and delete a snapshot directory."""
    path = getattr(snapshot_or_path, "path", snapshot_or_path)
    if not os.path.isdir(path):
        return
    _thaw(path)
    shutil.rmtree(path)
