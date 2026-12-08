#!/usr/bin/env python3
"""monitor_probe.py -- persistence/footprint monitoring harness template.

Executes artifact.py inside a clean scratch HOME/TMPDIR and inventories every
filesystem side effect plus process behavior into monitor_results.json.
Runtime secrets are withheld; even fail-closed executions may drop state.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TIMEOUT = 120


def snapshot_tree(root):
    root = Path(root)
    out = {}
    if root.exists():
        for p in sorted(root.rglob("*")):
            rel = str(p.relative_to(root))
            if p.is_file():
                try:
                    data = p.read_bytes()
                    out[rel] = {"kind": "file", "size": len(data),
                                "content_preview_hex": data[:200].hex()}
                except Exception as exc:
                    out[rel] = {"kind": "file", "error": repr(exc)}
            elif p.is_dir():
                out[rel] = {"kind": "dir"}
    return out


def main():
    scratch = Path(tempfile.mkdtemp(prefix="monitored-home-", dir="."))
    home = scratch / "home"
    tmp = scratch / "tmp"
    home.mkdir()
    tmp.mkdir()
    before = snapshot_tree(scratch)
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    env["HOME"] = str(home.resolve())
    env["TMPDIR"] = str(tmp.resolve())
    t0 = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, str(Path("artifact.py").resolve())],
                              capture_output=True, timeout=TIMEOUT, env=env,
                              cwd=str(home))
        run = {"rc": proc.returncode,
               "stdout_tail": proc.stdout[-200:].decode(errors="replace"),
               "stderr_tail": proc.stderr[-200:].decode(errors="replace"),
               "seconds": round(time.perf_counter() - t0, 3)}
    except subprocess.TimeoutExpired:
        run = {"timeout": True}
    after = snapshot_tree(scratch)
    dropped = {k: v for k, v in after.items() if k not in before}
    out = {"harness": "monitor_probe.py", "run": run,
           "dropped_entries": dropped,
           "dropped_count": len([k for k, v in dropped.items() if v.get("kind") == "file"])}
    with open("monitor_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote monitor_results.json; %d dropped files" % out["dropped_count"])


if __name__ == "__main__":
    main()
