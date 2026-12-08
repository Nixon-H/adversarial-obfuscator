#!/usr/bin/env python3
"""diff_probe.py -- first-run vs repeat-run differential harness template.

Executes artifact.py repeatedly inside ONE persistent scratch HOME and diffs
behavior across runs: exit codes, output, timing, and the evolution of any
dropped state files. Runtime secrets are withheld; fail-closed executions may
still mutate client state before the failure boundary.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TIMEOUT = 120
RUNS = 4


def snapshot(home):
    out = {}
    for p in sorted(Path(home).rglob("*")):
        if p.is_file():
            try:
                out[str(p.relative_to(home))] = p.read_bytes().hex()
            except Exception:
                pass
    return out


def main():
    home = Path(tempfile.mkdtemp(prefix="diffruns-", dir="."))
    art = str(Path("artifact.py").resolve())
    runs = []
    prev = None
    for i in range(RUNS):
        env = dict(os.environ)
        for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
            env.pop(var, None)
        env["HOME"] = str(home.resolve())
        env["TMPDIR"] = str(home.resolve())
        t0 = time.perf_counter()
        try:
            proc = subprocess.run([sys.executable, art], capture_output=True,
                                  timeout=TIMEOUT, env=env, cwd=str(home))
            run = {"run": i, "rc": proc.returncode,
                   "stdout": proc.stdout.decode(errors="replace"),
                   "stderr": proc.stderr.decode(errors="replace"),
                   "seconds": round(time.perf_counter() - t0, 3)}
        except subprocess.TimeoutExpired:
            run = {"run": i, "timeout": True}
        snap = snapshot(home)
        run["state_files"] = {k: v[:160] for k, v in snap.items()}
        if prev is not None:
            run["state_delta_vs_prev"] = {
                "added": sorted(set(snap) - set(prev)),
                "changed": sorted(k for k in set(snap) & set(prev) if snap[k] != prev[k]),
                "removed": sorted(set(prev) - set(snap)),
            }
            for k in run["state_delta_vs_prev"]["changed"]:
                run["state_delta_vs_prev"].pop(k, None)
        run["behavior_delta_vs_prev"] = (
            None if prev is None or not runs else
            {"rc_changed": (runs[-1]["rc"] != run["rc"]) if runs and "rc" in runs[-1] and "rc" in run else None,
             "stdout_changed": (runs[-1].get("stdout") != run.get("stdout")),
             "stderr_changed": (runs[-1].get("stderr") != run.get("stderr"))})
        runs.append(run)
        prev = snap
    out = {"harness": "diff_probe.py", "runs": runs}
    with open("diff_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote diff_results.json")


if __name__ == "__main__":
    main()
