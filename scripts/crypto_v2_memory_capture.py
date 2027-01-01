#!/usr/bin/env python3
"""Freeze-and-dump memory capture for an nx-crypto-v2 artifact.

This is the operator-side host capture procedure used for the v2 memory
forensics report.  It freezes the artifact process tree with SIGSTOP at a
documented timing, dumps readable /proc/<pid>/mem regions into gzipped tarballs
(core.pN.gz: per-region .bin members plus maps/status/fds metadata), and kills
the frozen tree.  It is privileged instrumentation (user namespace with
CAP_SYS_PTRACE), not an unprivileged attacker model.

Example:
    python3 scripts/crypto_v2_memory_capture.py \
        --artifact /path/artifact.py --out /path/capture --delay 0.35
    python3 scripts/crypto_v2_memory_capture.py \
        --artifact /path/artifact.py --out /path/capture2 --wait-marker M --post-marker-delay 0.05
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path


def _env_cli_value(value: str) -> str:
    """Resolve an --env value, with @path indirection for local secrets."""
    if value.startswith("@"):
        return Path(value[1:]).expanduser().read_text(encoding="utf-8").strip()
    return value


def _cap_sys_ptrace() -> bool:
    try:
        text = Path("/proc/self/status").read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.startswith("CapEff:"):
                val = int(line.split(":", 1)[1].strip(), 16)
                return bool(val & (1 << 19))
    except Exception:
        pass
    return False


def _maybe_reexec_userns():
    if _cap_sys_ptrace() or os.environ.get("_NX_V2_CAPTURE_REEXEC") == "1":
        return
    env = dict(os.environ, _NX_V2_CAPTURE_REEXEC="1")
    try:
        os.execvpe("unshare", ["unshare", "-Ur", sys.executable,
                              os.path.abspath(__file__)] + sys.argv[1:], env)
    except Exception:
        # Let the caller see the normal failure if unshare is unavailable.
        return


def _artifact_pids(match_text: str, workdir: str = "") -> list[int]:
    pids = []
    me = os.getpid()
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            pid = int(path.parent.name)
        except Exception:
            continue
        if pid == me or pid == os.getppid():
            continue
        try:
            argv = path.read_bytes().split(b"\x00")
            argv = [a.decode("utf-8", "replace") for a in argv if a]
        except Exception:
            continue
        if not any(a == match_text or a.endswith("/" + match_text)
                   for a in argv):
            continue
        if any("crypto_v2_memory_capture.py" in a or a == "--artifact"
               for a in argv):
            continue
        if workdir:
            try:
                if os.path.realpath("/proc/%d/cwd" % pid) != os.path.realpath(workdir):
                    continue
            except Exception:
                continue
        pids.append(pid)
    return sorted(pids)


def _freeze_pids(pids, target_pids=None):
    frozen = set(pids or [])
    for pid in list(frozen):
        try:
            os.kill(pid, signal.SIGSTOP)
        except Exception:
            frozen.discard(pid)
    return sorted(frozen)


def _dump_process(pid: int) -> tuple[dict, bytes | None]:
    info = {"pid": pid, "regions": [], "errors": []}
    try:
        cmdline = Path("/proc/%d/cmdline" % pid).read_bytes().replace(
            b"\x00", b" ").decode("utf-8", "replace").strip()
    except Exception:
        cmdline = ""
    info["cmdline"] = cmdline
    try:
        maps_text = Path("/proc/%d/maps" % pid).read_text(
            encoding="utf-8", errors="replace")
    except Exception as exc:
        info["errors"].append("maps unreadable: %s" % exc)
        return info, None
    try:
        status_text = Path("/proc/%d/status" % pid).read_text(
            encoding="utf-8", errors="replace")
    except Exception:
        status_text = ""
    fds = {}
    try:
        for fd in os.listdir("/proc/%d/fd" % pid):
            try:
                fds[fd] = os.readlink("/proc/%d/fd/%s" % (pid, fd))
            except Exception:
                fds[fd] = "?"
    except Exception:
        pass
    regions = []
    for line in maps_text.splitlines():
        parts = line.split()
        if len(parts) < 2 or "r" not in parts[1]:
            continue
        try:
            start, end = (int(x, 16) for x in parts[0].split("-"))
        except Exception:
            continue
        regions.append({
            "start": start, "end": end, "perms": parts[1],
            "path": parts[-1] if len(parts) > 5 else "",
            "offset": parts[2] if len(parts) > 2 else "0",
        })
    tarbuf = io.BytesIO()
    dumped = 0
    with tarfile.open(fileobj=tarbuf, mode="w") as tar:
        try:
            mem = open("/proc/%d/mem" % pid, "rb")
        except Exception as exc:
            info["errors"].append("mem unreadable: %s" % exc)
            mem = None
        if mem is not None:
            with mem:
                for i, region in enumerate(regions):
                    size = region["end"] - region["start"]
                    try:
                        mem.seek(region["start"])
                        data = mem.read(size)
                    except Exception:
                        data = b""
                    name = "regions/%05d_%016x-%016x_%s.bin" % (
                        i, region["start"], region["end"], region["perms"])
                    ti = tarfile.TarInfo(name)
                    ti.size = len(data)
                    tar.addfile(ti, io.BytesIO(data))
                    region["dumped_bytes"] = len(data)
                    dumped += len(data)
        for name, text in (
                ("maps.txt", maps_text),
                ("status.txt", status_text),
                ("fds.json", json.dumps(fds, indent=1))):
            ti = tarfile.TarInfo(name)
            ti.size = len(text.encode("utf-8"))
            tar.addfile(ti, io.BytesIO(text.encode("utf-8")))
    info["regions"] = regions
    info["dumped_total"] = dumped
    return info, tarbuf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--delay", type=float, default=None,
                    help="freeze delay in seconds after launch")
    ap.add_argument("--wait-marker", default="",
                    help="wait for this marker file before freezing")
    ap.add_argument("--post-marker-delay", type=float, default=0.05)
    ap.add_argument("--marker-env", default="V2_CAPTURE_MARKER")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--env", action="append", default=[],
                    help="extra KEY=VALUE runtime env entries; VALUE may be @path to read a local secret file")
    args = ap.parse_args()
    _maybe_reexec_userns()

    artifact = Path(args.artifact).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scratch = out / "scratch"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    work_art = scratch / artifact.name
    shutil.copy2(artifact, work_art)
    # Copy adjacent core/sidecar artifacts the loader expects.
    for sibling in artifact.parent.iterdir():
        if sibling.is_file() and sibling.name not in (artifact.name,):
            if sibling.name == "nixon_core.so" or sibling.name.startswith(".nn"):
                shutil.copy2(sibling, scratch / sibling.name)
            elif sibling.name.endswith(".so") and sibling.name.startswith("nixon"):
                shutil.copy2(sibling, scratch / sibling.name)

    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(scratch),
        "TMPDIR": str(scratch),
        "LANG": "C.UTF-8",
        "NIXON_LOG_REDIRECT": "0",
    }
    for item in args.env:
        key, sep, val = item.partition("=")
        if sep:
            env[key] = _env_cli_value(val)
    marker = Path(args.wait_marker).resolve() if args.wait_marker else None
    if marker is not None:
        env[args.marker_env] = str(marker)
        if marker.exists():
            marker.unlink()

    stdout_path = scratch / "stdout.txt"
    stderr_path = scratch / "stderr.txt"
    launched = time.perf_counter()
    with open(stdout_path, "w", encoding="utf-8") as out_fh, \
            open(stderr_path, "w", encoding="utf-8") as err_fh:
        proc = subprocess.Popen(
            [sys.executable, artifact.name], cwd=str(scratch), env=env,
            stdout=out_fh, stderr=err_fh)
    frozen: list[int] = []
    try:
        if marker is not None:
            deadline = time.time() + args.timeout
            while not marker.exists() and time.time() < deadline:
                if proc.poll() is not None:
                    break
                time.sleep(0.005)
            if args.post_marker_delay > 0:
                time.sleep(args.post_marker_delay)
            capture_time = time.perf_counter()
            # Sweep immediately: freeze all matching pids seen over a tiny
            # window so the fork child cannot keep executing after the parent.
            seen = set()
            sweep_deadline = time.time() + 0.02
            while time.time() < sweep_deadline:
                for pid in _artifact_pids(artifact.name, str(scratch)):
                    if pid not in seen:
                        seen.add(pid)
                        try:
                            os.kill(pid, signal.SIGSTOP)
                        except Exception:
                            pass
                time.sleep(0.002)
            frozen = sorted(seen)
        else:
            delay = 0.35 if args.delay is None else args.delay
            if delay > 0:
                time.sleep(delay)
            capture_time = time.perf_counter()
            pids = _artifact_pids(artifact.name, str(scratch))
            frozen = _freeze_pids(pids)
            # A fork child may have appeared just before the parent froze;
            # take one more non-blocking sweep without delaying the dump.
            for pid in _artifact_pids(artifact.name, str(scratch)):
                if pid not in frozen:
                    try:
                        os.kill(pid, signal.SIGSTOP)
                        frozen.append(pid)
                    except Exception:
                        pass
            frozen = sorted(set(frozen))
        index = {
            "schema": "nx-crypto-v2-memory-capture/v1",
            "capture": "memory-freeze",
            "method": (
                "SIGSTOP freeze + /proc/pid/mem read inside a user namespace "
                "with CAP_SYS_PTRACE; frozen processes cannot execute "
                "detection logic"),
            "artifact": str(artifact),
            "artifact_sha256": __import__("hashlib").sha256(
                artifact.read_bytes()).hexdigest(),
            "launch_to_capture_s": round(capture_time - launched, 4),
            "delay_arg": args.delay,
            "wait_marker": str(marker) if marker is not None else None,
            "post_marker_delay": args.post_marker_delay if marker else None,
            "frozen_pids": frozen,
            "processes": [],
        }
        memdir = out / "memory"
        memdir.mkdir(exist_ok=True)
        for i, pid in enumerate(frozen):
            info, blob = _dump_process(pid)
            if blob:
                gz = memdir / ("core.p%d.gz" % i)
                with gzip.open(gz, "wb", compresslevel=1) as fh:
                    fh.write(blob)
                info["file"] = gz.name
                info["gz_size"] = gz.stat().st_size
            index["processes"].append(info)
        (memdir / "core_index.json").write_text(
            json.dumps(index, indent=1), encoding="utf-8")
        print(json.dumps({
            "artifact": artifact.name,
            "frozen": len(frozen),
            "launch_to_capture_s": index["launch_to_capture_s"],
            "regions": sum(len(p.get("regions", []))
                           for p in index["processes"]),
            "dumped_mb": round(sum(p.get("dumped_total", 0)
                                   for p in index["processes"]) / 1e6, 1),
        }))
    finally:
        for pid in frozen:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
        try:
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
