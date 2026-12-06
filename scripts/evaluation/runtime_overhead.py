"""Measure actual runtime overhead of protected vs unprotected code."""
import time
import subprocess
import sys
from typing import Dict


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
    """
    times = []
    failures = []
    output_mismatches = 0
    # LA-513: every input used to execute as `[sys.executable, path]` --
    # native binaries, packed executables, and non-Python artifacts failed
    # or errored rather than producing a runtime comparison.  Execute the
    # artifact the way its own format demands: ELF/Mach-O/PE or
    # execute-bit binaries run directly; Python sources go through the
    # interpreter.
    cmd = _artifact_command(script_path) + list(argv or [])
    for i in range(iterations):
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                cmd, capture_output=True, timeout=timeout,
                cwd=cwd, env=env, input=input_data)
            elapsed = time.perf_counter() - start
            if proc.returncode != 0:
                failures.append({
                    "iteration": i,
                    "kind": "nonzero_exit",
                    "returncode": proc.returncode,
                    "stderr": proc.stderr.decode(errors="replace")[-500:],
                })
                continue
            if (expected_output is not None
                    and proc.stdout != expected_output):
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
            })
    result = {
        "iterations": iterations,
        "successful_iterations": len(times),
        "failures": failures,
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
    }
