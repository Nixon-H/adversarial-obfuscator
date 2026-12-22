"""
measure.py

Purpose:
    Execute a workload process repeatedly and record wall time, CPU
    time and peak resident set size per run, then summarise the
    repeats with dispersion statistics so a reader can tell a real
    difference from host noise.

Architectural Role:
    The measurement primitive of the sandbox. It owns process
    creation so that the kernel's per-child accounting (wait4 rusage)
    is attributed to exactly one run -- subprocess reaps children
    itself, which loses that attribution.

Dependencies:
    stdlib (os, signal, statistics, time).

Security Relevance:
    Children are started in their own session and killed by process
    group on timeout, so a workload cannot outlive its measurement or
    leave a background process skewing later runs.
"""

from __future__ import annotations

import hashlib
import os
import signal
import statistics
import threading
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Mapping, Optional, Sequence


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


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_once(argv: Sequence[str], cwd: str, env: Mapping[str, str],
             stdout_path: str, stderr_path: str, timeout_s: float) -> Sample:
    """Run ``argv`` once and return its resource usage.

    The child is forked and exec'd directly rather than through
    subprocess so that ``os.wait4`` yields the rusage of this child
    alone: ``ru_maxrss`` is then the peak RSS of the workload and the
    descendants it reaped, in KiB, and the CPU times are its own.
    """
    argv = list(argv)
    if not argv:
        raise MeasurementError("empty argv")
    out_fd = os.open(stdout_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    err_fd = os.open(stderr_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    null_fd = os.open(os.devnull, os.O_RDONLY)
    start_ns = time.monotonic_ns()
    pid = os.fork()
    if pid == 0:  # pragma: no cover - child process
        try:
            os.setsid()
            os.dup2(null_fd, 0)
            os.dup2(out_fd, 1)
            os.dup2(err_fd, 2)
            os.chdir(cwd)
            os.execve(argv[0], argv, dict(env))
        except BaseException:
            os._exit(127)
    for fd in (out_fd, err_fd, null_fd):
        os.close(fd)

    # A blocking wait4 returns the instant the child exits; polling with
    # backoff would add up to one poll interval to every wall time. The
    # timeout is enforced from a timer thread instead.
    killed = threading.Event()

    def _on_timeout():
        killed.set()
        _kill_group(pid)

    timer = threading.Timer(timeout_s, _on_timeout)
    timer.daemon = True
    timer.start()
    try:
        while True:
            try:
                _wpid, status, usage = os.wait4(pid, 0)
                break
            except InterruptedError:  # pragma: no cover - PEP 475 retries already
                continue
    finally:
        timer.cancel()
    wall_ns = time.monotonic_ns() - start_ns

    return Sample(
        wall_ns=wall_ns,
        user_ns=int(usage.ru_utime * 1e9),
        sys_ns=int(usage.ru_stime * 1e9),
        max_rss_kib=int(usage.ru_maxrss),
        exit_code=os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1,
        signal_number=os.WTERMSIG(status) if os.WIFSIGNALED(status) else 0,
        timed_out=killed.is_set(),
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
