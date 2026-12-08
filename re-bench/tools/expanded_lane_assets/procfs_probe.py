#!/usr/bin/env python3
"""procfs_probe.py -- /proc-only runtime observation harness template.

Launches artifact.py and polls /proc/<pid> entries for the main process and
any children it spawns, recording the lifecycle of maps/fd/status/thread data
into procfs_results.json. No ptrace, no gdb, no strace -- procfs reads only.
Runtime secrets are withheld.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

POLL_INTERVAL = 0.05
TIMEOUT = 120


def read_safe(path, limit=20000):
    try:
        data = Path(path).read_bytes()[:limit]
        return data.decode(errors="replace")
    except Exception:
        return None


def snapshot_pid(pid):
    base = "/proc/%d" % pid
    snap = {}
    for entry in ("status", "cmdline", "environ"):
        val = read_safe(os.path.join(base, entry), 4000)
        if val is not None:
            snap[entry] = val.replace("\x00", "\n")[:1500]
    maps = read_safe(os.path.join(base, "maps"))
    if maps is not None:
        interesting = []
        for line in maps.splitlines():
            if any(tag in line for tag in ("rwx", "r-x") ) or "memfd" in line or "anon" in line or "[heap]" in line:
                interesting.append(line.strip())
        snap["exec_or_anon_maps"] = interesting[:80]
        snap["maps_count"] = len(maps.splitlines())
    fd_dir = os.path.join(base, "fd")
    try:
        snap["fds"] = sorted(
            "%s->%s" % (fd, os.readlink(os.path.join(fd_dir, fd)))
            for fd in os.listdir(fd_dir))[:80]
    except Exception:
        pass
    task_dir = os.path.join(base, "task")
    try:
        snap["threads"] = len(os.listdir(task_dir))
    except Exception:
        pass
    children = read_safe(os.path.join(base, "task", str(pid), "children"), 500)
    if children:
        snap["children"] = children.split()
    return snap


def main():
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    proc = subprocess.Popen([sys.executable, "artifact.py"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    timeline = []
    seen_pids = set()
    t0 = time.perf_counter()
    while proc.poll() is None and (time.perf_counter() - t0) < TIMEOUT:
        stamp = round(time.perf_counter() - t0, 3)
        entry = {"t": stamp, "pids": {}}
        pids = {proc.pid}
        for pid in list(seen_pids):
            pids.add(pid)
        for pid in sorted(pids):
            snap = snapshot_pid(pid)
            if snap:
                entry["pids"][str(pid)] = snap
                for child in snap.get("children", []):
                    try:
                        seen_pids.add(int(child))
                    except ValueError:
                        pass
        if entry["pids"]:
            timeline.append(entry)
        time.sleep(POLL_INTERVAL)
    try:
        out, err = proc.communicate(timeout=10)
        final = {"rc": proc.returncode,
                 "stdout_tail": out[-200:].decode(errors="replace"),
                 "stderr_tail": err[-200:].decode(errors="replace")}
    except subprocess.TimeoutExpired:
        proc.kill()
        final = {"timeout": True}
    out_doc = {"harness": "procfs_probe.py", "final": final,
               "timeline_samples": len(timeline), "timeline": timeline[-60:],
               "seen_pids": sorted(seen_pids | {proc.pid})}
    with open("procfs_results.json", "w", encoding="utf-8") as fh:
        json.dump(out_doc, fh, indent=2)
    print("wrote procfs_results.json; %d timeline samples" % len(timeline))


if __name__ == "__main__":
    main()
