"""Memory-extraction probe: what does a RUNNING artefact leave readable?

The static probes answer "what can an analyst read off the artefact". This one
answers the question the security review actually cares about: an attacker who
executes the artefact and dumps its memory. Without it, "nothing is
recoverable" is not a measured claim -- every earlier number in this harness
was static.

Method (no debugger required, no ptrace-scope change):

  1. run the artefact under the real interpreter, in its own directory;
  2. poll /proc/<pid>/maps and read every READABLE private mapping while the
     process is alive -- this is what `gcore` would capture, minus the
     ptrace handshake;
  3. scan those bytes for the payload's ground-truth secrets and identifiers;
  4. also scan the process's regular-file fds to separate "decrypted payload
     in heap" from "the loader's own literals".

The scan runs repeatedly during startup and again just before exit, because
moving decryption means the window matters: a section is plaintext for a short
interval. The probe therefore reports the MAXIMUM match count seen across all
samples, not a single snapshot -- a single snapshot is how a moving-decryption
scheme gets scored as clean by accident.

Reading /proc/<pid>/mem needs ptrace attach on Linux (kernel.yama.ptrace_scope
allows a parent to read its own child, which is what we do here), so this works
without privileges: we are the parent.

Safety notes (the probe audits hostile code, so it must not itself be a
liability):
  * the target is executed with a LIST argv and no shell, so a path
    containing spaces or metacharacters cannot become a command;
  * the target path must resolve to a regular file that the caller passed
    explicitly; it is absolute-ised once and never rebuilt from strings;
  * every /proc path is built from a validated integer pid.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time

_BOUNDARY_CACHE = {}         # needle -> compiled boundary regex
_READ_CHUNK = 1 << 20        # 1 MiB per read() call
_MAX_MAP_BYTES = 96 << 20    # cap per mapping so a huge heap does not stall


def _validated_target(artefact_path):
    """Resolve the artefact to an absolute regular file, or raise.

    No globbing, no shell, no relative traversal: the probe only ever executes
    a path the caller named, and refuses anything that is not a plain file.
    """
    if not artefact_path:
        raise ValueError("artefact_path is required")
    full = os.path.realpath(os.path.abspath(artefact_path))
    if not os.path.isfile(full):
        raise ValueError("artefact_path is not a regular file: %r"
                         % (artefact_path,))
    return full


def _proc(pid, leaf):
    """Build /proc/<pid>/<leaf> from a validated integer pid (no string input)."""
    if not isinstance(pid, int) or pid <= 0:
        raise ValueError("pid must be a positive int")
    return "/proc/%d/%s" % (pid, leaf)


def _readable_private_maps(pid):
    """Yield (start, end, perms, path) for readable private mappings."""
    try:
        with open(_proc(pid, "maps")) as fh:
            rows = fh.readlines()
    except OSError:
        return
    for row in rows:
        parts = row.split()
        if len(parts) < 2:
            continue
        try:
            lo_s, hi_s = parts[0].split("-")
            lo, hi = int(lo_s, 16), int(hi_s, 16)
        except ValueError:
            continue
        perms = parts[1]
        if "r" not in perms:
            continue
        path = parts[5] if len(parts) >= 6 else ""
        # Exclude ANY read-only file-backed mapping. Measured 2026-11-18: the
        # old filter only skipped a few extensions, so `/usr/bin/python3.13`
        # (no extension, r-xp) passed through and its own symbol strings were
        # counted as recovered payload names. `main` matched `__main__` in the
        # interpreter's data and `seal` matched interpreter internals, which
        # made the probe report 2/3 payload names recovered when nothing of the
        # payload was present. That is the same false-positive class as the
        # earlier names_from_payload bug (substring matching), and it made an
        # executing artefact look leakier than it is.
        # A payload's constants live in writable private memory (heap, [anon],
        # writable data) -- that is what this probe should measure.
        if path and "w" not in perms:
            continue
        # LA-1111: the function contracts to yield PRIVATE mappings but the
        # pre-fix never inspected the p/s bit -- writable SHARED mappings
        # (including file-backed shared memory) were scanned, conflating
        # external file contents with process-private plaintext.
        if len(perms) >= 4 and perms[3] != "p":
            continue
        yield lo, hi, perms, path


def _dump_region(fd, lo, size):
    """pread a region; returns bytes actually read (short reads are normal).

    `fd` is an integer descriptor: os.pread does not accept file objects.
    """
    try:
        return os.pread(fd, size, lo)
    except OSError:
        return b""


def _scan_blob(blob, needles):
    """Which needles appear in this byte range, at IDENTIFIER boundaries?

    Word boundaries matter here. Measured 2026-11-18: a plain `n in blob`
    test reported the payload name `main` whenever the interpreter's `__main__`
    string was present, which is always. That is the same substring bug as the
    earlier names_from_payload false positive, and it inflated this probe's
    recovery count. An identifier is only "recovered" if it appears as a whole
    token, not as a fragment of unrelated text.
    """
    hits = set()
    for n in needles:
        if not n:
            continue
        pat = _BOUNDARY_CACHE.get(n)
        if pat is None:
            pat = re.compile(rb"(?<![A-Za-z0-9_])" + re.escape(n)
                             + rb"(?![A-Za-z0-9_])")
            _BOUNDARY_CACHE[n] = pat
        if pat.search(blob):
            hits.add(n)
    return hits


def _fds_text(pid, scope_dir=None):
    """Concatenate the contents of the process's regular-file fds.

    LA-1114: this scan exists to separate heap plaintext from the loader's
    own file literals -- not to read arbitrary host files.  A hostile or
    compromised artefact could otherwise open sensitive files and have the
    PROBE pull up to 1 MiB of each into the probe process.  Every fd is now
    validated before a single byte is read:

      * the link target must resolve to a REGULAR file (fstat, not the
        symlink text -- a dangling or exotic target is skipped);
      * the resolved path must stay inside the artefact's own directory
        tree when a scope is given (the probe's operational scope);
      * reads remain capped (1 MiB per fd).
    """
    import stat as _stat
    out = []
    try:
        names = os.listdir(_proc(pid, "fd"))
    except OSError:
        return b""
    scope_real = os.path.realpath(scope_dir) if scope_dir else None
    for name in names:
        if not name.isdigit():
            continue
        p = _proc(pid, "fd/" + name)
        try:
            tgt = os.readlink(p)
        except OSError:
            continue
        if tgt.startswith(("/dev/", "pipe:", "socket:", "anon_inode:")):
            continue
        # unresolved-snapshot paths carry a " (deleted)" suffix; those fds
        # are still readable through the link but their path cannot be
        # scoped, so they are out of scope by construction.
        if tgt.endswith(" (deleted)"):
            continue
        if scope_real is not None:
            real = os.path.realpath(tgt)
            if real != scope_real and not real.startswith(scope_real + os.sep):
                continue
        try:
            with open(p, "rb") as fh:
                if not _stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                    continue
                out.append(fh.read(1 << 20))
        except OSError:
            continue
    return b"\n".join(out)


def probe_memory_extraction(artefact_path, target=None, timeout=180,
                            samples=24, settle=0.03):
    """Run the artefact and measure what its live memory exposes.

    Returns a structured result with the maximum observed recovery across
    samples, so a scheme that is plaintext only briefly is still caught.
    """
    target = target or {}
    secrets = [s.encode() for s in target.get("secrets", []) if s]
    # Some ground-truth names are indistinguishable from interpreter vocabulary
    # and are therefore NOT measurable by a byte scan: `main` matches
    # python3.13's "can't make main interpreter", the version banner
    # "3.13.5 (main, ...)" and ld-linux's "<main program>", all of which are
    # mapped in every Python process before the artefact even runs -- measured
    # 2026-11-18. Counting those as payload recovery is a false positive of the
    # same class as the loader-vocabulary bug in ai_probe. They are reported
    # separately as `unmeasurable_names` rather than silently dropped, so the
    # denominator stays honest.
    _AMBIGUOUS = {"main", "init", "run", "test", "setup", "start", "load",
                  "get", "set", "update", "process", "make", "read", "write"}
    names = [n.encode() for n in target.get("names", [])
             if n and n not in _AMBIGUOUS]
    unmeasurable = [n for n in target.get("names", []) if n in _AMBIGUOUS]
    needles = secrets + names

    try:
        full = _validated_target(artefact_path)
    except ValueError as exc:
        return {"probe": "memory_extraction", "ran": False,
                "error": str(exc)}

    env = dict(os.environ, NIXON_LOG_REDIRECT="0")
    argv = [sys.executable, full]          # list argv, shell=False by default
    workdir = os.path.dirname(full)
    try:
        proc = subprocess.Popen(argv, cwd=workdir, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env, shell=False)
    except OSError as exc:
        return {"probe": "memory_extraction", "error": str(exc)[:200],
                "ran": False}

    # LA-1113: per-SAMPLE hit sets.  The documented metric is the maximum
    # simultaneous match count in any one snapshot; unioning every hit ever
    # seen answers a different question (cumulative exposure over the run)
    # and inflates the result for values exposed in disjoint windows.
    # Cumulative exposure is still reported -- as its own honestly-named
    # field, because it is operationally interesting -- but the headline
    # recovered counts are per-snapshot maxima.
    sample_secret_hits = []
    sample_name_hits = []
    cum_secret = set()
    cum_name = set()
    map_counts = []
    regions_seen = set()
    samples_taken = 0
    read_bytes = 0
    read_failures = 0
    # LA-1112: the timeout argument was accepted and never used -- the only
    # hard waits were fixed 30-second process waits.  It is now the
    # wall-clock deadline for the whole measurement: sampling stops when it
    # passes, and the final process wait gets only what remains.
    deadline = time.monotonic() + timeout
    # A payload that exits in a few milliseconds yields ONE sample, which is
    # exactly the situation a moving-decryption scheme would be scored clean
    # in by accident. Measured 2026-11-18: a 3-line plain payload produced
    # samples=1 and missed its own module-level secret, while the same payload
    # held open for 2s reported it. So `samples` is reported alongside the
    # result: a single-sample measurement is visible as low confidence rather
    # than passing as a clean sweep.
    try:
        # The fd is opened ONCE and reused, which is what an attacker would
        # do -- but that means a prctl that lands AFTER the open does not
        # block us, it only makes every pread fail. Measured 2026-11-18: after
        # adding PR_SET_DUMPABLE=0 to the loader the probe reported
        # samples=150, blocked=None, 0 secrets -- a FALSE clean result, because
        # every read returned b"" and nothing recorded that. A successful read
        # is therefore counted, and `blocked` is derived from reads that all
        # failed rather than only from the open() call.
        with open(_proc(proc.pid, "mem"), "rb", buffering=0) as mem:
            memfd = mem.fileno()
            for _ in range(samples):
                if proc.poll() is not None:
                    break
                if time.monotonic() >= deadline:
                    break
                distinct = set()
                snap_secret = set()
                snap_name = set()
                for lo, hi, perms, path in _readable_private_maps(proc.pid):
                    size = min(hi - lo, _MAX_MAP_BYTES)
                    if size <= 0:
                        continue
                    distinct.add((lo, path))
                    regions_seen.add(path or "[anon]")
                    off = 0
                    # LA-1110: chunks were scanned independently, so a needle
                    # straddling the 1 MiB boundary was invisible though a
                    # real memory dump contains it contiguously.  Each scan
                    # now prepends the previous chunk's tail (max needle
                    # length - 1 bytes), closing the boundary exactly.
                    max_needle = max((len(n) for n in needles), default=0)
                    carry = b""
                    while off < size:
                        want = min(_READ_CHUNK, size - off)
                        blob = _dump_region(memfd, lo + off, want)
                        if not blob:
                            read_failures += 1
                            break
                        read_bytes += len(blob)
                        window = carry + blob
                        found = _scan_blob(window, needles)
                        # boundary-straddling hits count once: dedupe by
                        # the per-snapshot set semantics already present
                        for f in found:
                            (snap_secret if f in secrets else snap_name).add(f)
                        carry = blob[-(max_needle - 1):] if max_needle > 1 else b""
                        off += len(blob)
                sample_secret_hits.append(snap_secret)
                sample_name_hits.append(snap_name)
                cum_secret |= snap_secret
                cum_name |= snap_name
                map_counts.append(len(distinct))
                samples_taken += 1
                time.sleep(settle)
            # One last pass on whatever is still mapped -- a snapshot of
            # its own, counted as one (LA-1113).
            try:
                snap_secret = set()
                snap_name = set()
                for lo, hi, perms, path in _readable_private_maps(proc.pid):
                    size = min(hi - lo, _MAX_MAP_BYTES)
                    if size > 0:
                        blob = _dump_region(memfd, lo, size)
                        for f in _scan_blob(blob, needles):
                            (snap_secret if f in secrets else snap_name).add(f)
                if snap_secret or snap_name:
                    sample_secret_hits.append(snap_secret)
                    sample_name_hits.append(snap_name)
                    cum_secret |= snap_secret
                    cum_name |= snap_name
            except OSError:
                pass
            try:
                # fd evidence is file content, not memory, and is scoped to
                # the artefact's own directory tree (LA-1114).  It is a
                # single snapshot of the fd state, accounted as its own
                # sample so disjoint windows cannot inflate each other.
                fdblob = _fds_text(proc.pid, scope_dir=workdir)
                fd_hits = _scan_blob(fdblob, needles)
                if fd_hits:
                    snap_secret = {f for f in fd_hits if f in secrets}
                    snap_name = set(fd_hits) - snap_secret
                    sample_secret_hits.append(snap_secret)
                    sample_name_hits.append(snap_name)
                    cum_secret |= snap_secret
                    cum_name |= snap_name
            except OSError:
                pass
    except (OSError, PermissionError) as exc:
        proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        # EACCES here is the §4 anti-dump control WORKING, not a probe
        # failure: PR_SET_DUMPABLE=0 makes /proc/<pid>/mem unreadable to any
        # other process, this one included. Report it as `blocked` so a clean
        # secret count is never inferred from an unreadable process -- the
        # distinction matters, because otherwise hardening and a broken probe
        # produce the same "0 secrets" line.
        _blocked = isinstance(exc, PermissionError) or \
            getattr(exc, "errno", None) == 13
        return {
            "probe": "memory_extraction",
            "ran": True,
            "blocked": bool(_blocked),
            "samples": samples_taken,
            "secrets_total": len(secrets),
            "secrets_recovered": 0,
            "names_total": len(names),
            "names_recovered": 0,
            "secrets_hit": [],
            "names_hit": [],
            "error": "%s: %s" % (type(exc).__name__, exc),
            "note": ("process refused memory reads (anti-dump active); "
                     "external dump channel closed, NOT a clean memory scan"
                     if _blocked else
                     "could not read /proc/<pid>/mem; treat as NOT MEASURED"),
        }
    finally:
        try:
            # LA-1112: what remains of the caller's budget, never a fresh
            # fixed 30 s beyond it.
            remaining = max(1.0, deadline - time.monotonic())
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    # A run where every pread failed proves nothing about what memory holds:
    # it means the process stopped letting us look. Report that as `blocked`
    # so the caller can never read it as "0 secrets recovered".
    _all_failed = read_bytes == 0 and read_failures > 0
    # LA-1113: the documented maximum simultaneous exposure in any ONE
    # sample; the cumulative union is reported separately and never
    # silently substituted for it.
    best_secret = max(sample_secret_hits, key=len) if sample_secret_hits else set()
    best_name = max(sample_name_hits, key=len) if sample_name_hits else set()
    return {
        "probe": "memory_extraction",
        "ran": True,
        "blocked": bool(_all_failed),
        "samples": samples_taken,
        "bytes_read": read_bytes,
        "read_failures": read_failures,
        "max_mapped_regions": max(map_counts) if map_counts else 0,
        "region_kinds": sorted(r for r in regions_seen)[:20],
        "secrets_total": len(secrets),
        "secrets_recovered": len(best_secret),
        "secrets_hit": [s.decode() for s in sorted(best_secret)],
        "secrets_cumulative": len(cum_secret),
        "secrets_cumulative_hit": [s.decode() for s in sorted(cum_secret)],
        "names_total": len(names),
        "names_recovered": len(best_name),
        "names_hit": [n.decode() for n in sorted(best_name)],
        "names_cumulative": len(cum_name),
        "names_cumulative_hit": [n.decode() for n in sorted(cum_name)],
        "unmeasurable_names": unmeasurable,
        "note": ("every memory read failed: the process refused inspection "
                 "(anti-dump active). External dump channel closed -- this is "
                 "NOT a clean memory scan." if _all_failed else ""),
        "evidence": "literal byte match in a readable private mapping or "
                    "regular-file fd of the LIVE process; max across samples",
    }
