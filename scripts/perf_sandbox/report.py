"""
report.py

Purpose:
    Record the host and interpreter fingerprint a measurement was
    taken on, assemble the JSON result document, and render the
    human-readable Markdown summary.

Architectural Role:
    The output half of the sandbox. Numbers without the fingerprint
    are not reproducible evidence, so the fingerprint is part of the
    result document rather than a separate note.

Dependencies:
    stdlib (os, platform, sys, time); /proc and /sys are read when
    present and simply omitted when they are not.

Security Relevance:
    The fingerprint is deliberately limited to hardware, kernel and
    interpreter facts. No environment variables, user names, or paths
    outside the sandbox are recorded, so a result document can be
    published alongside a claim without leaking operator context.
"""

from __future__ import annotations

import os
import platform
import sys
import time
from typing import Dict, List, Optional, Sequence

SCHEMA_VERSION = 1

_GOVERNOR_GLOB = "/sys/devices/system/cpu/cpu%d/cpufreq/scaling_governor"
_BOOST_PATHS = (
    "/sys/devices/system/cpu/cpufreq/boost",
    "/sys/devices/system/cpu/intel_pstate/no_turbo",
)


def _read(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return None


def _cpu_model() -> Optional[str]:
    text = _read("/proc/cpuinfo")
    if not text:
        return None
    for line in text.splitlines():
        if line.lower().startswith(("model name", "cpu model")):
            return line.split(":", 1)[1].strip()
    return None


def _mem_total_mib() -> Optional[float]:
    text = _read("/proc/meminfo")
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1]) / 1024.0
    return None


def _governors() -> List[str]:
    found = []
    for index in range(os.cpu_count() or 1):
        value = _read(_GOVERNOR_GLOB % index)
        if value and value not in found:
            found.append(value)
    return found


def _boost_state() -> Dict[str, str]:
    state = {}
    for path in _BOOST_PATHS:
        value = _read(path)
        if value is not None:
            state[path] = value
    return state


def host_fingerprint() -> Dict[str, object]:
    """Facts a third party needs to judge whether numbers transfer."""
    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:  # pragma: no cover - platform without loadavg
        load1 = load5 = load15 = -1.0
    return {
        "python_version": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "cpu_model": _cpu_model(),
        "cpu_count": os.cpu_count(),
        "mem_total_mib": _mem_total_mib(),
        "scaling_governors": _governors(),
        "cpu_boost": _boost_state(),
        "loadavg": {"1m": load1, "5m": load5, "15m": load15},
    }


def stability_notes(fingerprint: Dict[str, object]) -> List[str]:
    """Host conditions that make repeats disagree, stated up front."""
    notes = []
    governors = fingerprint.get("scaling_governors") or []
    if governors and any(g != "performance" for g in governors):
        notes.append(
            "CPU frequency governor is %s, not 'performance': clock ramping widens "
            "wall-time spread between repeats." % "/".join(sorted(set(governors))))
    boost = fingerprint.get("cpu_boost") or {}
    if boost.get("/sys/devices/system/cpu/cpufreq/boost") == "1" or \
            boost.get("/sys/devices/system/cpu/intel_pstate/no_turbo") == "0":
        notes.append(
            "Turbo/boost is enabled: sustained runs clock lower than short ones, so "
            "absolute times are not comparable across hosts.")
    load = fingerprint.get("loadavg") or {}
    cpu_count = fingerprint.get("cpu_count") or 1
    if isinstance(load, dict) and isinstance(load.get("1m"), (int, float)):
        if load["1m"] > max(1.0, 0.5 * cpu_count):
            notes.append(
                "1-minute load average was %.2f on %d CPUs at run start: the host was "
                "not quiet." % (load["1m"], cpu_count))
    return notes


def build_report(snapshot, results: Sequence[Dict[str, object]],
                 fingerprint: Optional[Dict[str, object]] = None,
                 started_at: Optional[float] = None,
                 pinned_env: Optional[Dict[str, str]] = None) -> Dict[str, object]:
    """Assemble the result document for a sandbox run."""
    fingerprint = fingerprint or host_fingerprint()
    started_at = started_at if started_at is not None else time.time()
    return {
        "schema_version": SCHEMA_VERSION,
        "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started_at)),
        "finished_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "snapshot": snapshot.as_dict(),
        "host": fingerprint,
        "pinned_env": dict(pinned_env or {}),
        "stability_notes": stability_notes(fingerprint),
        "workloads": list(results),
    }


def _fmt(value: float) -> str:
    return "%.1f" % value if value >= 10 else "%.2f" % value


def render_markdown(report: Dict[str, object]) -> str:
    """Render the result document as a Markdown summary."""
    snapshot = report["snapshot"]
    host = report["host"]
    lines = [
        "# Performance and memory measurements",
        "",
        "Revision `%s`%s, snapshot digest `%s` (%d files)."
        % (snapshot["revision"][:12], " + uncommitted changes" if snapshot["dirty"] else "",
           snapshot["digest"][:12], snapshot["file_count"]),
        "Taken %s on %s, Python %s, %s x %s."
        % (report["started_at_utc"], host.get("kernel"), host.get("python_version"),
           host.get("cpu_count"), host.get("cpu_model") or host.get("machine")),
        "",
        "| Workload | Runs | Wall ms (median) | Wall rel. MAD | CPU ms (median) "
        "| Peak RSS MiB (median) | Same output | Status |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for entry in report["workloads"]:
        summary = entry.get("summary")
        if not summary:
            lines.append("| `%s` | - | - | - | - | - | - | %s |"
                         % (entry["name"], entry.get("status", "failed")))
            continue
        lines.append("| `%s` | %d | %s | %.1f%% | %s | %s | %s | %s |" % (
            entry["name"],
            summary["successful_runs"],
            _fmt(summary["wall_ms"]["median"]),
            100.0 * summary["wall_ms"]["relative_mad"],
            _fmt(summary["cpu_ms"]["median"]),
            _fmt(summary["max_rss_mib"]["median"]),
            {True: "yes", False: "NO", None: "n/a"}[entry.get("stdout_consistent", True)],
            entry.get("status", "ok"),
        ))
    notes = report.get("stability_notes") or []
    if notes:
        lines += ["", "## Measurement caveats", ""]
        lines += ["- %s" % note for note in notes]
    lines += [
        "",
        "## What these numbers are",
        "",
        "- Each workload ran as its own process against a write-protected copy of the "
        "tree; the copy and the source were re-digested after every run.",
        "- Wall time is `CLOCK_MONOTONIC`; CPU time and peak RSS come from the kernel's "
        "`wait4` accounting for that process and the children it reaped.",
        "- The median is the headline figure and relative MAD is the disagreement "
        "between repeats; a figure with a large relative MAD is host noise, not a "
        "property of the code.",
    ]
    return "\n".join(lines) + "\n"
