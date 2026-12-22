"""
perf_sandbox

Purpose:
    Read-only measurement sandbox for reproducible performance and
    memory numbers taken from this repository. The tree under
    measurement is copied into a write-protected snapshot, every
    workload runs as a separate process against that snapshot with a
    pinned environment, and the snapshot plus the source tree are
    re-digested afterwards so a measurement run that mutated anything
    is a hard error instead of a silent confound.

Architectural Role:
    Measurement infrastructure. It does not participate in the build
    pipeline and never links into an emitted artifact; it exists so
    perf/memory claims about the pipeline can be reproduced by a third
    party from a recorded environment fingerprint.

Dependencies:
    stdlib only (git is invoked for file enumeration and revision id).

Security Relevance:
    The sandbox is the reason a benchmark cannot quietly rewrite the
    tree it is measuring: the snapshot is frozen read-only, the child
    environment is scrubbed of inherited credentials, and writes are
    confined to a scratch directory outside the snapshot.

Usage:
    python3 scripts/perf_sandbox/run.py --list
    python3 scripts/perf_sandbox/run.py --repeats 7 --out results/
"""

from .measure import Sample, measure_workload, summarize
from .report import build_report, render_markdown
from .snapshot import (
    ReadOnlyEnforcementError,
    Snapshot,
    SnapshotError,
    build_snapshot,
    digest_paths,
    release_snapshot,
    verify_snapshot,
)
from .workloads import WORKLOADS, Workload, get_workload, workload_names

__all__ = [
    "ReadOnlyEnforcementError",
    "Sample",
    "Snapshot",
    "SnapshotError",
    "WORKLOADS",
    "Workload",
    "build_report",
    "build_snapshot",
    "digest_paths",
    "get_workload",
    "measure_workload",
    "release_snapshot",
    "render_markdown",
    "summarize",
    "verify_snapshot",
    "workload_names",
]
