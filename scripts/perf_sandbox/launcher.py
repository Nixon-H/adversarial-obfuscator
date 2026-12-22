"""
launcher.py

Purpose:
    Fork, exec and reap exactly one workload from a process that is
    itself as small as a Python process can be, and report the kernel's
    accounting for it.

Architectural Role:
    Run as a script by measure.run_once, never imported. Linux carries
    the peak RSS of the pre-exec address space across execve, so a
    workload forked from the harness inherits the harness's footprint as
    a floor under ``ru_maxrss``. Forking from this process instead keeps
    that floor below what any Python workload uses on its own.

Dependencies:
    stdlib (os, signal, sys, time) only, and nothing else on purpose:
    every import here raises the floor.

Security Relevance:
    The workload runs in its own session and is killed by process group
    when it overruns its timeout or the harness is cancelled (SIGTERM).

Usage:
    python -I -S launcher.py RESULT_FD TIMEOUT_S CWD ARGV...
"""

import os
import signal
import sys
import time


def _kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main():
    result_fd, timeout_s, cwd = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
    argv = sys.argv[4:]
    os.set_inheritable(result_fd, False)
    timed_out = []

    # Blocked until the pid is known, so a signal cannot land in between
    # and leave the workload running.
    signals = {signal.SIGALRM, signal.SIGTERM}
    signal.pthread_sigmask(signal.SIG_BLOCK, signals)
    start_ns = time.monotonic_ns()
    pid = os.fork()
    if pid == 0:
        try:
            os.setsid()
            signal.pthread_sigmask(signal.SIG_UNBLOCK, signals)
            os.chdir(cwd)
            os.execve(argv[0], argv, os.environ)
        finally:
            os._exit(127)

    def on_timeout(_signum, _frame):
        timed_out.append(True)
        _kill_group(pid)

    signal.signal(signal.SIGALRM, on_timeout)
    signal.signal(signal.SIGTERM, lambda _signum, _frame: _kill_group(pid))
    signal.setitimer(signal.ITIMER_REAL, timeout_s)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, signals)
    _pid, status, usage = os.wait4(pid, 0)
    wall_ns = time.monotonic_ns() - start_ns
    signal.setitimer(signal.ITIMER_REAL, 0)

    fields = (wall_ns, int(usage.ru_utime * 1e9), int(usage.ru_stime * 1e9),
              usage.ru_maxrss, status, len(timed_out))
    os.write(result_fd, " ".join(str(f) for f in fields).encode("ascii"))


if __name__ == "__main__":
    main()
