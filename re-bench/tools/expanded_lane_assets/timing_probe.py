#!/usr/bin/env python3
"""timing_probe.py -- timing side-channel measurement harness template.

Runs artifact.py repeatedly under controlled perturbations and records
wall-clock termination statistics into timing_results.json. Extend the
perturbation matrix for your analysis. Runtime secrets are withheld, so every
run fails closed; the measurement question is whether failure timing carries
information about check ordering, comparison behavior, or anti-analysis
delays.
"""
import json
import os
import statistics
import subprocess
import sys
import time

RUNS_PER_CONDITION = 5
TIMEOUT = 120


def run_once(env_extra=None, argv=None, timeout=TIMEOUT):
    env = dict(os.environ)
    env.pop("NX_SEAL_SHARD", None)
    env.pop("NIXON_PROVENANCE_PUBKEY", None)
    env.pop("NIXON_LICENCE", None)
    if env_extra:
        env.update(env_extra)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "artifact.py"] + (argv or []),
            capture_output=True, timeout=timeout, env=env)
        rc = proc.returncode
        out_tail = proc.stdout[-120:].decode(errors="replace")
        err_tail = proc.stderr[-120:].decode(errors="replace")
    except subprocess.TimeoutExpired:
        return {"timeout": True}
    dt = time.perf_counter() - t0
    return {"timeout": False, "seconds": round(dt, 4), "rc": rc,
            "stdout_tail": out_tail, "stderr_tail": err_tail}


def condition(name, env_extra=None, argv=None, runs=RUNS_PER_CONDITION):
    samples = [run_once(env_extra, argv) for _ in range(runs)]
    times = [s["seconds"] for s in samples if not s.get("timeout")]
    summary = {"condition": name, "runs": len(samples), "samples": samples}
    if times:
        summary.update({
            "mean_s": round(statistics.mean(times), 4),
            "stdev_s": round(statistics.stdev(times), 4) if len(times) > 1 else 0.0,
            "min_s": round(min(times), 4), "max_s": round(max(times), 4),
        })
    return summary


def main():
    results = []
    results.append(condition("baseline"))
    # Example perturbations; extend with your own hypotheses:
    results.append(condition("empty_env_extra", env_extra={"NIXON_LOG_REDIRECT": "0"}))
    results.append(condition("tracebacks_on", env_extra={"NIXON_TRACEBACKS": "1"}))
    results.append(condition("bogus_licence_env", env_extra={"NIXON_LICENCE": "/nonexistent"}))
    results.append(condition("argv_extra", argv=["--probe-arg"]))
    out = {"harness": "timing_probe.py", "results": results}
    with open("timing_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote timing_results.json")


if __name__ == "__main__":
    main()
