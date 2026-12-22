#!/usr/bin/env python3
"""
run.py

Purpose:
    Entry point of the read-only measurement sandbox: freeze a
    snapshot of the tree, run the declared workloads against it in a
    pinned environment, verify after every run that nothing was
    mutated, and write the JSON and Markdown result documents.

Architectural Role:
    Orchestrator. It owns the scratch layout (the only writable area a
    workload sees) and the pinned child environment that makes repeats
    comparable.

Dependencies:
    scripts.perf_sandbox.{snapshot,measure,workloads,report}; stdlib.

Security Relevance:
    The child environment is built from nothing rather than inherited:
    no credential-bearing variables, no user site-packages, no
    bytecode writes. A workload therefore cannot pick up operator
    secrets or write into the interpreter's caches.

Usage:
    python3 scripts/perf_sandbox/run.py --list
    python3 scripts/perf_sandbox/run.py --repeats 7
    python3 scripts/perf_sandbox/run.py --workload obfuscate_payload \\
        --out results/perf
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.perf_sandbox.measure import measure_workload  # noqa: E402
from scripts.perf_sandbox.report import (  # noqa: E402
    build_report, host_fingerprint, render_markdown,
)
from scripts.perf_sandbox.snapshot import (  # noqa: E402
    SnapshotError, build_snapshot, release_snapshot, verify_snapshot,
)
from scripts.perf_sandbox.workloads import WORKLOADS, get_workload  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Pinned for reproducibility, not for convenience: hash randomisation moves
# dict and set iteration order (and with it the work a transform does),
# bytecode writes would fail against a frozen tree, locale and timezone
# change formatting paths, and the user site directory makes the measured
# interpreter depend on whatever the operator installed.
PINNED_ENV = {
    "LANG": "C",
    "LC_ALL": "C",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONHASHSEED": "0",
    "PYTHONNOUSERSITE": "1",
    "PYTHONUNBUFFERED": "1",
    "PYTHONUTF8": "1",
    "SOURCE_DATE_EPOCH": "0",
    "TZ": "UTC",
    # The pipeline's own logging redirect, off so logging cost is attributed
    # to the workload rather than to a background writer.
    "NIXON_LOG_REDIRECT": "0",
}


def _child_env(snapshot_path: str, scratch: str) -> dict:
    """Build the child environment from scratch; nothing is inherited."""
    env = dict(PINNED_ENV)
    env["PATH"] = "/usr/bin:/bin"
    env["HOME"] = os.path.join(scratch, "home")
    env["PYTHONPATH"] = snapshot_path
    for key in ("TMPDIR", "TMP", "TEMP"):
        env[key] = os.path.join(scratch, "tmp")
    return env


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Reproducible performance and memory measurements taken against a "
                    "write-protected snapshot of this repository.")
    parser.add_argument("--list", action="store_true",
                        help="list the available workloads and exit")
    parser.add_argument("--workload", action="append", default=None,
                        help="workload to measure (repeatable; default: all)")
    parser.add_argument("--repeats", type=int, default=None,
                        help="measured runs per workload (default: per-workload)")
    parser.add_argument("--warmups", type=int, default=None,
                        help="discarded runs before measurement (default: per-workload)")
    parser.add_argument("--out", default=None,
                        help="result directory (default: a timestamped directory under TMPDIR)")
    return parser.parse_args(argv)


def _default_out_dir() -> str:
    # mkdtemp, not a predictable name: on a shared temp directory another
    # user could pre-create the path and plant symlinks for the reports.
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return tempfile.mkdtemp(prefix="nixon-perf-sandbox-%s-" % stamp)


def main(argv=None) -> int:
    args = _parse_args(argv)
    if args.list:
        for workload in WORKLOADS:
            print("%-24s %s" % (workload.name, workload.summary))
        return 0

    names = args.workload or [w.name for w in WORKLOADS]
    try:
        selected = [get_workload(name) for name in names]
    except KeyError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    out_dir = os.path.abspath(args.out or _default_out_dir())
    os.makedirs(out_dir, exist_ok=True)
    scratch = os.path.join(out_dir, "scratch")
    logs = os.path.join(out_dir, "logs")
    for path in (os.path.join(scratch, "tmp"), os.path.join(scratch, "home"), logs):
        os.makedirs(path, exist_ok=True)

    snapshot_dir = os.path.join(out_dir, "snapshot")
    started_at = time.time()
    fingerprint = host_fingerprint()
    print("[perf-sandbox] freezing snapshot of %s" % ROOT, flush=True)
    try:
        snapshot = build_snapshot(ROOT, snapshot_dir)
    except SnapshotError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    print("[perf-sandbox] snapshot %s (%d files, %.1f MiB), read-only enforced"
          % (snapshot.digest[:12], snapshot.file_count, snapshot.byte_count / (1 << 20)),
          flush=True)

    env = _child_env(snapshot.path, scratch)
    results = []
    exit_code = 0
    try:
        for workload in selected:
            repeats = args.repeats if args.repeats is not None else workload.default_repeats
            warmups = args.warmups if args.warmups is not None else workload.default_warmups
            print("[perf-sandbox] %s: %d warmup + %d measured runs"
                  % (workload.name, warmups, repeats), flush=True)
            entry = measure_workload(
                argv=workload.argv(sys.executable, snapshot.path, scratch),
                cwd=scratch,
                env=env,
                log_dir=logs,
                label=workload.name,
                repeats=repeats,
                warmups=warmups,
                timeout_s=workload.timeout_s,
                after_each=lambda: verify_snapshot(snapshot),
            )
            entry["name"] = workload.name
            entry["summary_text"] = workload.summary
            if not workload.deterministic_output:
                entry["stdout_consistent"] = None
            elif not entry["stdout_consistent"]:
                entry["status"] = "nondeterministic"
            results.append(entry)
            if entry["status"] != "ok":
                exit_code = 1
                print("[perf-sandbox] %s: %s (%d failed runs; see %s)"
                      % (workload.name, entry["status"], entry["failed_runs"], logs),
                      file=sys.stderr, flush=True)
            else:
                summary = entry["summary"]
                print("[perf-sandbox] %s: %.1f ms wall (median), %.1f MiB peak RSS"
                      % (workload.name, summary["wall_ms"]["median"],
                         summary["max_rss_mib"]["median"]), flush=True)
    except SnapshotError as exc:
        print("error: measurement invalidated: %s" % exc, file=sys.stderr)
        return 1
    finally:
        report = build_report(snapshot, results, fingerprint=fingerprint,
                              started_at=started_at, pinned_env=PINNED_ENV)
        json_path = os.path.join(out_dir, "results.json")
        md_path = os.path.join(out_dir, "results.md")
        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, sort_keys=True)
            fh.write("\n")
        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(report))
        release_snapshot(snapshot)

    print("\n" + render_markdown(report))
    print("[perf-sandbox] results: %s" % json_path)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
