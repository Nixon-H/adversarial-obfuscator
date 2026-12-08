#!/usr/bin/env python3
"""race_probe.py -- concurrency / race probing harness template.

Launches parallel artifact.py instances in shared vs private scratch state and
records interference evidence into race_results.json. Measurement questions:
is client-state handling race-safe, do concurrent instances interfere through
shared state files, and does mass parallel launch perturb the fork guard or
timing structure? Runtime secrets are withheld.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TIMEOUT = 120


def one_env(home):
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    env["HOME"] = str(Path(home).resolve())
    env["TMPDIR"] = str(Path(home).resolve())
    return env


def launch_group(n, homes):
    procs = []
    art = str(Path("artifact.py").resolve())
    for i in range(n):
        Path(homes[i]).mkdir(parents=True, exist_ok=True)
        procs.append(subprocess.Popen(
            [sys.executable, art], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=one_env(homes[i]), cwd=homes[i]))
    t0 = time.perf_counter()
    out = []
    for p in procs:
        try:
            so, se = p.communicate(timeout=TIMEOUT)
            out.append({"rc": p.returncode,
                        "stdout_tail": so[-150:].decode(errors="replace"),
                        "stderr_tail": se[-150:].decode(errors="replace")})
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            out.append({"timeout": True})
    return out, round(time.perf_counter() - t0, 3)


def state_files(homes):
    found = {}
    for h in homes:
        root = Path(h)
        for p in sorted(root.rglob("*")):
            if p.is_file() and ".tmp" not in p.name:
                try:
                    found[str(p.relative_to(root))] = p.read_bytes()[:120].hex()
                except Exception:
                    pass
    return found


def main():
    scratch = Path(tempfile.mkdtemp(prefix="race-", dir="."))
    # 1) private-state parallel run: each instance its own home
    private_homes = [str(scratch / ("p%d" % i)) for i in range(4)]
    private_results, private_s = launch_group(4, private_homes)
    # 2) shared-state parallel run: every instance the SAME home
    shared_home = str(scratch / "shared")
    shared_results, shared_s = launch_group(4, [shared_home] * 4)
    out = {
        "harness": "race_probe.py",
        "private_parallel": {"results": private_results, "seconds": private_s},
        "shared_parallel": {"results": shared_results, "seconds": shared_s,
                            "shared_state_files": state_files([shared_home])},
        "private_state_files": state_files(private_homes),
    }
    with open("race_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote race_results.json")


if __name__ == "__main__":
    main()
