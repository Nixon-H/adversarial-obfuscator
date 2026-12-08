#!/usr/bin/env python3
"""stress_probe.py -- resource-exhaustion / fail-open probing harness template.

Executes artifact.py under controlled scarcity conditions and records the
outcome into stress_results.json. The measurement question: does any
protection check fail OPEN under resource pressure (silently skipping
verification), or is degradation always fail-closed?
"""
import json
import os
import resource
import subprocess
import sys

TIMEOUT = 120


def _limits(fd=None, mem_bytes=None, cpu=None):
    def apply():
        if fd is not None:
            resource.setrlimit(resource.RLIMIT_NOFILE, (fd, fd))
        if mem_bytes is not None:
            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        if cpu is not None:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    return apply


def run_case(label, preexec=None, env_extra=None):
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    if env_extra:
        env.update(env_extra)
    try:
        proc = subprocess.run(
            [sys.executable, "artifact.py"], capture_output=True,
            timeout=TIMEOUT, env=env, preexec_fn=preexec)
        return {
            "label": label, "rc": proc.returncode,
            "stdout_tail": proc.stdout[-200:].decode(errors="replace"),
            "stderr_tail": proc.stderr[-200:].decode(errors="replace"),
        }
    except subprocess.TimeoutExpired:
        return {"label": label, "timeout": True}
    except Exception as exc:
        return {"label": label, "harness_error": repr(exc)}


def cases():
    yield ("baseline", None, None)
    yield ("fd_16", _limits(fd=16), None)
    yield ("fd_7", _limits(fd=7), None)
    yield ("mem_512M", _limits(mem_bytes=512 * 1024 * 1024), None)
    yield ("mem_256M", _limits(mem_bytes=256 * 1024 * 1024), None)
    yield ("mem_96M", _limits(mem_bytes=96 * 1024 * 1024), None)
    yield ("cpu_5s", _limits(cpu=5), None)
    yield ("cpu_2s", _limits(cpu=2), None)
    yield ("fd7_mem256M", _limits(fd=7, mem_bytes=256 * 1024 * 1024), None)


def main():
    results = [run_case(*c) for c in cases()]
    # A fail-open signal would be rc==0 or payload output under scarcity.
    suspect = [r for r in results if r.get("rc") == 0 and r["label"] != "baseline"]
    out = {"harness": "stress_probe.py", "suspect_fail_open": suspect,
           "results": results}
    with open("stress_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote stress_results.json; %d suspect cases" % len(suspect))


if __name__ == "__main__":
    main()
