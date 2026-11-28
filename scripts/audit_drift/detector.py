"""
audit_drift/detector.py

Purpose:
Detects "audit drift" — a condition where source files have been modified after
audit reports were generated, meaning the reports no longer reflect the actual
code. Hashes source files, inventories build reports, and produces a staleness
score.

Security Relevance:
Audit drift undermines the entire audit process. If source code changes but
audit reports are not regenerated, the reports are misleading. This detector
provides an automated check to enforce that audit artifacts stay in sync with
source.

What it misses:
- Content-only changes that produce the same SHA-256 hash (hash collision).
- Reports that are present but contain stale data (the detector only checks
  existence, not report content accuracy).
- Non-.py source files (config, YAML, JSON sources).

Dependencies:
- hashlib (standard library)

Audit check summary:
- hash_source_files: computes SHA-256 of every .py file under scripts/
- inventory_reports: lists report files (json, md, txt) in build/
- detect_drift: for each source file, checks if a corresponding report exists
- compute_staleness_score: 100.0 = fully current, 0.0 = fully stale
"""
from __future__ import annotations

import hashlib
import json  # noqa: F401 (this line binds a name used by an embedded template)
import os


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class AuditDriftDetector:
    """
    AuditDriftDetector

    Purpose:
    Detects audit drift by comparing source file hashes against report
    inventory. A file is "drifted" if no corresponding report exists.

    Lifecycle:
    Created by detect_audit_drift(); all checks run in sequence.

    Security:
    Protects against the scenario where source changes silently invalidate
    previously generated audit reports.
    """
    def __init__(self, root_dir: str | None = None, build_dir: str | None = None):
        self.root = root_dir or _ROOT
        self.build_dir = build_dir or os.path.join(self.root, "build")
        self.scripts_dir = os.path.join(self.root, "scripts")
        self.source_snapshot: dict[str, dict] = {}
        self.report_inventory: list[dict] = []
        self.drifted_files: list[dict] = []

    def hash_source_files(self) -> dict[str, dict]:
        """
        hash_source_files

        Purpose:
        Walks the scripts/ directory and computes SHA-256 hash, size, and
        mtime for every .py file.

        Inputs:
        None

        Outputs:
        Dict mapping relative path to hash/size/mtime info.
        """
        snapshot: dict[str, dict] = {}
        if not os.path.isdir(self.scripts_dir):
            return snapshot
        for root, dirs, files in os.walk(self.scripts_dir):
            dirs[:] = [d for d in dirs if not d.startswith("__") and not d.startswith(".") and d != "__pycache__"]
            for fname in files:
                if fname.endswith(".py"):
                    fpath = os.path.join(root, fname)
                    rel = os.path.relpath(fpath, self.root)
                    with open(fpath, "rb") as f:
                        content = f.read()
                    snapshot[rel] = {
                        "hash": hashlib.sha256(content).hexdigest(),
                        "size": len(content),
                        "mtime": os.path.getmtime(fpath),
                    }
        self.source_snapshot = snapshot
        return snapshot

    def inventory_reports(self) -> list[dict]:
        """
        inventory_reports

        Purpose:
        Lists all JSON, MD, and TXT report files in the build/ directory.

        Inputs:
        None

        Outputs:
        List of dicts with file name, path, size, mtime, and whether the
        report contains source hashes.
        """
        inventory: list[dict] = []
        if not os.path.isdir(self.build_dir):
            self.report_inventory = inventory
            return inventory
        for fname in sorted(os.listdir(self.build_dir)):
            if fname.endswith(".json") or fname.endswith(".md") or fname.endswith(".txt"):
                fpath = os.path.join(self.build_dir, fname)
                has_baseline = self._check_baseline_in_file(fpath)
                inventory.append({
                    "file": fname,
                    "path": fpath,
                    "size": os.path.getsize(fpath),
                    "mtime": os.path.getmtime(fpath),
                    "has_source_hashes": has_baseline,
                })
        self.report_inventory = inventory
        return inventory

    def _check_baseline_in_file(self, fpath: str) -> bool:
        """
        _check_baseline_in_file

        Purpose:
        Reads the first 4096 bytes of a file to check for baseline-related
        keywords (sha256, hash, source).

        Inputs:
        fpath — path to the report file

        Outputs:
        True if baseline keywords are found.
        """
        try:
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read(4096)
            return "sha256" in content or "hash" in content.lower() or "source" in content.lower()
        except Exception:
            return False

    def load_baseline(self) -> dict | None:
        """
        load_baseline

        Purpose:
        Loads the audit baseline manifest (build/audit_baseline.json) if it
        exists. The baseline is the ONLY meaningful reference for drift:
        per-file hashes recorded at audit completion time.

        Outputs:
        The manifest dict, or None when no baseline has been recorded.
        """
        path = os.path.join(self.build_dir, "audit_baseline.json")
        if not os.path.isfile(path):
            self.baseline = None
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
                self.baseline = None
                return None
            self.baseline = manifest
            return manifest
        except Exception:
            self.baseline = None
            return None

    def detect_drift(self) -> list[dict]:
        """
        detect_drift

        Purpose:
        Compares current source-file hashes against the recorded audit
        baseline. A file is drifted when its hash differs from the baseline,
        never-audited when absent from the baseline, and deleted when the
        baseline names it but it no longer exists on disk.

        Honest absence contract: when no baseline has been recorded, drift
        detection is IMPOSSIBLE — the method returns an empty list and sets
        self.baseline_present False rather than fabricating per-file verdicts
        from report-file existence (the old vacuous contract, under which
        every file always 'drifted').

        Outputs:
        List of per-file dicts with source_file, current_hash, status.
        """
        self.drifted_files = []
        if not self.source_snapshot:
            self.hash_source_files()
        baseline = self.load_baseline()
        self.baseline_present = baseline is not None
        if baseline is None:
            return self.drifted_files
        baseline_files = baseline.get("files", {})
        for rel_path, info in self.source_snapshot.items():
            entry = baseline_files.get(rel_path)
            if entry is None:
                self.drifted_files.append({
                    "source_file": rel_path,
                    "current_hash": info["hash"],
                    "baseline_hash": None,
                    "status": "never_audited",
                })
            elif entry.get("hash") != info["hash"]:
                self.drifted_files.append({
                    "source_file": rel_path,
                    "current_hash": info["hash"],
                    "baseline_hash": entry.get("hash"),
                    "status": "drifted_since_baseline",
                })
        for rel_path in baseline_files:
            if rel_path not in self.source_snapshot:
                self.drifted_files.append({
                    "source_file": rel_path,
                    "current_hash": None,
                    "baseline_hash": baseline_files[rel_path].get("hash"),
                    "status": "deleted_since_audit",
                })
        return self.drifted_files

    def compute_staleness_score(self) -> float:
        """
        compute_staleness_score

        Purpose:
        100.0 = every current source file matches the audit baseline.
        Drifted and never-audited files each reduce the score in proportion
        to their share of the tree. Files deleted since the audit do not
        reduce the score (they cannot introduce unaudited behavior) but are
        still reported.

        Honest absence contract: with no baseline there is NO evidence of
        currency, so the score is 0.0 — never a fabricated middle value.
        """
        if not getattr(self, "baseline_present", False):
            return 0.0
        total_sources = len(self.source_snapshot)
        if total_sources == 0:
            return 100.0
        unaudited = sum(
            1 for d in self.drifted_files
            if d["status"] in ("drifted_since_baseline", "never_audited")
        )
        score = 100.0 * (total_sources - unaudited) / total_sources
        return max(0.0, round(score, 2))


BASELINE_FILENAME = "audit_baseline.json"


def record_baseline(root_dir: str | None = None, build_dir: str | None = None) -> dict:
    """
    record_baseline

    Purpose:
    Records the audit baseline manifest: per-file SHA-256 hashes of the
    scripts/ tree at audit completion time. This is THE reference the drift
    detector compares against — without it detection is impossible.

    Inputs:
    root_dir — repo root override; build_dir — output directory override

    Outputs:
    The manifest dict (also written atomically to build/audit_baseline.json).
    """
    import time
    detector = AuditDriftDetector(root_dir=root_dir, build_dir=build_dir)
    snapshot = detector.hash_source_files()
    manifest = {
        "version": 1,
        "recorded_at": time.time(),
        "files": {
            path: {"hash": info["hash"], "size": info["size"]}
            for path, info in snapshot.items()
        },
    }
    os.makedirs(detector.build_dir, exist_ok=True)
    out_path = os.path.join(detector.build_dir, BASELINE_FILENAME)
    tmp_path = out_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
    os.replace(tmp_path, out_path)
    return manifest


def detect_audit_drift(root_dir: str | None = None) -> dict:
    """
    detect_audit_drift

    Purpose:
    Convenience function that creates an AuditDriftDetector and runs the full
    drift detection pipeline.

    Outputs:
    Dict with source_snapshot, drifted_files, staleness_score, baseline
    provenance, and totals. baseline_present=False means detection was
    impossible — no verdicts are fabricated in that state.
    """
    detector = AuditDriftDetector(root_dir=root_dir)
    source_snapshot = detector.hash_source_files()
    detector.inventory_reports()
    drifted_files = detector.detect_drift()
    staleness_score = detector.compute_staleness_score()
    baseline = getattr(detector, "baseline", None)
    return {
        "baseline_present": bool(getattr(detector, "baseline_present", False)),
        "baseline_recorded_at": baseline.get("recorded_at") if baseline else None,
        "source_snapshot": {
            path: {"hash": info["hash"][:16], "size": info["size"]}
            for path, info in source_snapshot.items()
        },
        "drifted_files": drifted_files,
        "staleness_score": staleness_score,
        "total_source_files": len(source_snapshot),
        "total_drifted": len(drifted_files),
        "drifted_since_baseline": sum(1 for d in drifted_files if d["status"] == "drifted_since_baseline"),
        "never_audited": sum(1 for d in drifted_files if d["status"] == "never_audited"),
        "deleted_since_audit": sum(1 for d in drifted_files if d["status"] == "deleted_since_audit"),
    }


if __name__ == "__main__":
    import sys as _sys
    if "--record" in _sys.argv:
        m = record_baseline()
        print("baseline recorded: %d files" % len(m["files"]))
    else:
        r = detect_audit_drift()
        if not r["baseline_present"]:
            print("no audit baseline recorded — run with --record after completing audits")
        print("staleness: %.1f/100  drifted: %d  never-audited: %d  deleted: %d" % (
            r["staleness_score"], r["drifted_since_baseline"],
            r["never_audited"], r["deleted_since_audit"]))
