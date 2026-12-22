"""
measure.py

Purpose:
    Execute a workload process repeatedly and record wall time, CPU
    time and peak resident set size per run, then summarise the
    repeats with dispersion statistics so a reader can tell a real
    difference from host noise.

Architectural Role:
    The measurement primitive of the sandbox. Each run gets its own
    launcher process, so the kernel's per-child accounting (wait4
    rusage) is attributed to exactly one run and is not inflated by
    the harness's own memory.

Dependencies:
    stdlib (hashlib, os, statistics, subprocess); launcher.py, which
    is executed rather than imported.

Security Relevance:
    Children are started in their own session and killed by process
    group on timeout, so an overrunning workload cannot outlive its
    measurement and skew later runs.
"""

from __future__ import annotations

import hashlib
import os
import statistics
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Dict, List, Mapping, Optional, Sequence

_LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "launcher.py")


@dataclass(frozen=True)
class Sample:
    """One measured execution of a workload process."""

    wall_ns: int
    user_ns: int
    sys_ns: int
    max_rss_kib: int
    exit_code: int
    signal_number: int
    timed_out: bool

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and self.signal_number == 0 and not self.timed_out

    def as_dict(self) -> Dict[str, object]:
        data = dict(asdict(self))
        data["ok"] = self.ok
        return data


class MeasurementError(RuntimeError):
    """A workload could not be measured (spawn failure or non-zero exit)."""


def _rss_kib(max_rss: int, platform: str) -> int:
    """Normalise ``ru_maxrss``, which macOS reports in bytes, to KiB."""
    return max_rss // 1024 if platform == "darwin" else max_rss


def run_once(argv: Sequence[str], cwd: str, env: Mapping[str, str],
             stdout_path: str, stderr_path: str, timeout_s: float) -> Sample:
    """Run ``argv`` once and return its resource usage.

    The workload is forked by launcher.py rather than by this process:
    ``ru_maxrss`` keeps the pre-exec peak, so forking here would put the
    harness's own footprint under every reported figure.
    """
    argv = list(argv)
    if not argv:
        raise MeasurementError("empty argv")
    read_fd, write_fd = os.pipe()
    with open(read_fd, "rb") as result, \
            open(stdout_path, "wb") as out, open(stderr_path, "wb") as err:
        try:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-S", _LAUNCHER, str(write_fd), str(timeout_s), cwd] + argv,
                env=dict(env), stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                pass_fds=(write_fd,), start_new_session=True)
        finally:
            os.close(write_fd)
        try:
            payload = result.read()
            proc.wait()
        except BaseException:
            # The launcher is outside the terminal's process group, so
            # Ctrl+C reaches only this process and must be passed on.
            proc.terminate()
            proc.wait()
            raise
    if proc.returncode != 0 or not payload:
        raise MeasurementError(
            "launcher failed (rc=%d); see %s" % (proc.returncode, stderr_path))

    wall_ns, user_ns, sys_ns, max_rss, status, timed_out = (int(f) for f in payload.split())
    return Sample(
        wall_ns=wall_ns,
        user_ns=user_ns,
        sys_ns=sys_ns,
        max_rss_kib=_rss_kib(max_rss, sys.platform),
        exit_code=os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1,
        signal_number=os.WTERMSIG(status) if os.WIFSIGNALED(status) else 0,
        timed_out=bool(timed_out),
    )


def _dispersion(values: Sequence[float]) -> Dict[str, float]:
    ordered = sorted(values)
    med = statistics.median(ordered)
    mad = statistics.median([abs(v - med) for v in ordered]) if ordered else 0.0
    stdev = statistics.stdev(ordered) if len(ordered) > 1 else 0.0
    return {
        "min": ordered[0],
        "median": med,
        "max": ordered[-1],
        "mean": statistics.fmean(ordered),
        "stdev": stdev,
        "mad": mad,
        "relative_mad": (mad / med) if med else 0.0,
        "spread": (ordered[-1] - ordered[0]) / med if med else 0.0,
    }


def summarize(samples: Sequence[Sample]) -> Dict[str, object]:
    """Reduce repeats to per-metric statistics.

    The headline figure is the median rather than the mean: a run that
    lost the CPU to an unrelated process lengthens the mean and leaves
    the median alone, and ``relative_mad`` says how much the repeats
    disagreed, which is what decides whether a number is reportable.
    """
    good = [s for s in samples if s.ok]
    if not good:
        raise MeasurementError("no successful runs to summarize")
    return {
        "runs": len(samples),
        "successful_runs": len(good),
        "wall_ms": _dispersion([s.wall_ns / 1e6 for s in good]),
        "cpu_ms": _dispersion([(s.user_ns + s.sys_ns) / 1e6 for s in good]),
        "max_rss_mib": _dispersion([s.max_rss_kib / 1024.0 for s in good]),
    }


def measure_workload(argv: Sequence[str], cwd: str, env: Mapping[str, str],
                     log_dir: str, label: str, repeats: int, warmups: int,
                     timeout_s: float,
                     after_each: Optional[callable] = None) -> Dict[str, object]:
    """Run warmups, then ``repeats`` measured runs, and summarise them.

    Warmup runs are executed and discarded: the first run of a Python
    workload pays for cold page cache and bytecode compilation, which
    is a property of the host, not of the code being measured.
    ``after_each`` is the snapshot verification hook -- it runs after
    every execution, so a workload that mutates the tree is caught on
    the run that did it.
    """
    if repeats < 1:
        raise MeasurementError("repeats must be >= 1")
    os.makedirs(log_dir, exist_ok=True)
    samples: List[Sample] = []
    warmup_samples: List[Sample] = []
    stdout_digests: List[str] = []
    for index in range(warmups + repeats):
        is_warmup = index < warmups
        tag = "warmup%d" % index if is_warmup else "run%d" % (index - warmups)
        stdout_path = os.path.join(log_dir, "%s.%s.out" % (label, tag))
        sample = run_once(
            argv, cwd, env, stdout_path,
            os.path.join(log_dir, "%s.%s.err" % (label, tag)),
            timeout_s)
        if after_each is not None:
            after_each()
        (warmup_samples if is_warmup else samples).append(sample)
        if not is_warmup and sample.ok:
            with open(stdout_path, "rb") as fh:
                stdout_digests.append(hashlib.sha256(fh.read()).hexdigest())

    failed = [s for s in samples if not s.ok]
    result: Dict[str, object] = {
        "argv": list(argv),
        "warmups": warmups,
        "samples": [s.as_dict() for s in samples],
        "warmup_samples": [s.as_dict() for s in warmup_samples],
        "failed_runs": len(failed),
        # Identical stdout across repeats is the cheap evidence that every
        # repeat did the same work; a seeded workload that prints different
        # output per run is measuring a moving target.
        "stdout_consistent": len(set(stdout_digests)) <= 1,
    }
    if failed and len(failed) == len(samples):
        result["status"] = "failed"
        result["summary"] = None
        return result
    result["status"] = "ok" if not failed else "partial"
    result["summary"] = summarize(samples)
    return result
