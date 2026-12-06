"""Measure actual runtime overhead of protected vs unprotected code."""
import os
import signal
import subprocess
import sys
import tempfile
import time
from typing import Dict, Tuple


def _artifact_command(path: str) -> list:
    """Execution command for an artifact of any format.

    Native binaries (ELF/Mach-O/PE magic, or execute permission with no
    Python shebang) run directly; everything else is treated as a Python
    script.  Shebang-bearing artifacts execute through their own
    interpreter line when the execute bit is set.
    """
    import os as _os
    try:
        with open(path, "rb") as f:
            head = f.read(260)
    except OSError:
        return [sys.executable, path]
    if head[:4] == b"\x7fELF" or head[:2] == b"MZ" or head[:4] in (
            b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf",
            b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"):
        return [path]
    if head[:2] == b"#!" and _os.access(path, _os.X_OK):
        # executable script with its own interpreter line
        return [path]
    if not head[:2] == b"#!" and _os.access(path, _os.X_OK) and not path.endswith(".py"):
        # execute-bit binary without python extension or shebang
        if b"python" not in head[:200].lower():
            return [path]
    return [sys.executable, path]


def _restricted_environment() -> dict:
    """Minimum non-secret environment for an explicitly measured artifact.

    TMPDIR/TEMP/TMP are retained so the artifact can use the platform's
    temporary-file mechanism; credential-bearing and user-session variables
    are not inherited.  Callers may consciously pass a richer ``env`` when a
    legitimate artifact requires one.
    """
    controlled = {}
    for key in ("TMPDIR", "TEMP", "TMP", "SystemRoot", "SYSTEMROOT", "COMSPEC"):
        if key in os.environ:
            controlled[key] = os.environ[key]
    return controlled


def _kill_timed_out_process(proc: subprocess.Popen) -> None:
    """Kill a timed-out artifact and, on POSIX, its process group."""
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError):
            pass
    proc.kill()


def _execute_once(cmd: list, cwd: str, env: dict, input_data: bytes,
                  timeout: float) -> Tuple[float, int, bytes, bytes]:
    """Execute one controlled iteration and return elapsed/rc/stdout/stderr."""
    start = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=env,
        start_new_session=(os.name == "posix"),
    )
    try:
        stdout, stderr = proc.communicate(input=input_data, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_timed_out_process(proc)
        proc.communicate()
        raise
    elapsed = time.perf_counter() - start
    return elapsed, proc.returncode, stdout, stderr


def measure_execution_time(script_path: str, iterations: int = 3,
                           argv: list | None = None,
                           cwd: str | None = None,
                           env: dict | None = None,
                           input_data: bytes | None = None,
                           timeout: float = 30.0,
                           expected_output: bytes | None = None) -> Dict:
    """Measure execution time of a script over N iterations.

    LA-472: the old helper accepted no argv/cwd/environment/input/output
    validation, and any nonzero exit or timeout raised immediately --
    destroying every partial measurement already collected, so a flaky
    final iteration erased the whole benchmark.  The control surface is
    now real parameters, and failures are STRUCTURED EVIDENCE: each
    iteration records success/failure with its stderr or timeout class,
    timing statistics cover successful iterations only, and the failure
    count is part of the result -- a protected artifact that crashes is
    exactly the evidence the benchmark exists to capture.

    LA-514: calling this function is explicit consent to execute the
    artifact.  Even with that consent the default measurement surface is
    controlled: a fresh empty working directory per iteration, a scrubbed
    environment, closed stdin, a bounded timeout, and process-group kill on
    POSIX timeout.  These controls reduce accidental interaction but are
    not a sandbox: the artifact still has the caller's OS-user privileges,
    filesystem access, and network access unless the caller supplies a
    stronger external sandbox.  That boundary is reported in every result.
    """
    times = []
    failures = []
    output_mismatches = 0
    # The controlled cwd is intentionally not the caller's cwd, so artifact
    # paths must be anchored before command selection or relative paths would
    # become invalid inside the isolated working directory.
    script_path = os.path.abspath(script_path)
    # LA-513: every input used to execute as `[sys.executable, path]` --
    # native binaries, packed executables, and non-Python artifacts failed
    # or errored rather than producing a runtime comparison.  Execute the
    # artifact the way its own format demands: ELF/Mach-O/PE or
    # execute-bit binaries run directly; Python sources go through the
    # interpreter.
    cmd = _artifact_command(script_path) + list(argv or [])
    controlled_env = _restricted_environment() if env is None else dict(env)
    controlled_input = b"" if input_data is None else input_data
    for i in range(iterations):
        try:
            if cwd is None:
                with tempfile.TemporaryDirectory(prefix="nx-runtime-measure-") as isolated_cwd:
                    elapsed, returncode, stdout, stderr = _execute_once(
                        cmd, isolated_cwd, controlled_env, controlled_input, timeout)
            else:
                elapsed, returncode, stdout, stderr = _execute_once(
                    cmd, cwd, controlled_env, controlled_input, timeout)
            if returncode != 0:
                failures.append({
                    "iteration": i,
                    "kind": "nonzero_exit",
                    "returncode": returncode,
                    "stderr": stderr.decode(errors="replace")[-500:],
                })
                continue
            if expected_output is not None and stdout != expected_output:
                output_mismatches += 1
                failures.append({
                    "iteration": i,
                    "kind": "output_mismatch",
                })
                continue
            times.append(elapsed)
        except subprocess.TimeoutExpired:
            failures.append({
                "iteration": i,
                "kind": "timeout",
                "timeout": timeout,
                "process_group_killed": os.name == "posix",
            })
    result = {
        "iterations": iterations,
        "successful_iterations": len(times),
        "failures": failures,
        "output_mismatches": output_mismatches,
        "execution_boundary": {
            "consent": "direct caller invoked an execution-measurement API",
            "cwd": ("fresh empty temporary directory per iteration" if cwd is None
                    else "caller-supplied working directory"),
            "environment": ("restricted non-secret environment" if env is None
                            else "caller-supplied environment"),
            "stdin": "closed empty input" if input_data is None else "caller-supplied input",
            "timeout_seconds": timeout,
            "process_group_kill_on_timeout": os.name == "posix",
            "not_a_sandbox": (
                "artifact still executes with the caller's OS-user privileges; "
                "no filesystem, network, seccomp, or privilege isolation is claimed"),
        },
    }
    if times:
        result.update({
            "mean": sum(times) / len(times),
            "min": min(times),
            "max": max(times),
        })
    else:
        # no successful iteration: there is no timing evidence, and the
        # absence is explicit rather than a crash or a fabricated zero
        result.update({"mean": None, "min": None, "max": None})
    return result


def measure_runtime_overhead(unprotected_path: str, protected_path: str,
                             iterations: int = 3, **run_kwargs) -> Dict:
    """Measure runtime overhead of protection as (protected_time / unprotected_time).

    run_kwargs are the measure_execution_time control surface (argv,
    cwd, env, input_data, timeout, expected_output) applied to BOTH
    sides identically -- anything less would measure the harness, not
    the protection.
    """
    unprotected = measure_execution_time(unprotected_path, iterations, **run_kwargs)
    protected = measure_execution_time(protected_path, iterations, **run_kwargs)
    # LA-472: the ratio is only meaningful when BOTH sides produced
    # timing evidence.  A side that failed every iteration has no mean;
    # the honest verdict is unmeasurable-with-reason, not inf or a crash.
    if unprotected["mean"] is None or protected["mean"] is None:
        return {
            "unprotected": unprotected,
            "protected": protected,
            "overhead_ratio": None,
            "overhead_percentage": None,
            "unmeasurable": True,
            "reason": "no successful iterations on at least one side",
            "execution_boundary": unprotected.get("execution_boundary"),
        }
    overhead_ratio = protected["mean"] / unprotected["mean"] if unprotected["mean"] > 0 else float('inf')
    return {
        "unprotected": unprotected,
        "protected": protected,
        "overhead_ratio": overhead_ratio,
        "overhead_percentage": (overhead_ratio - 1.0) * 100,
        "unmeasurable": False,
        # unequal failure rates are themselves overhead evidence: a
        # protection scheme whose artifact crashes is not "free"
        "failure_count_delta": (
            len(protected["failures"]) - len(unprotected["failures"])),
        "execution_boundary": unprotected.get("execution_boundary"),
    }
