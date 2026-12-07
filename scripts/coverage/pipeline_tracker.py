"""
pipeline_tracker.py

Purpose:
Records which protections are applied or skipped for each function
during pipeline execution. Provides a real-time audit trail of
protection decisions.

Architectural Role:
Sits between the protection pipeline and the coverage map. Each
protection pass calls record_protection() or record_skip() as it
runs. The CoverageMap later queries this data to build accurate
coverage snapshots.

Execution Context:
Instantiated at pipeline start, shared across all protection passes
via pipeline_state.globals["tracker"]. Each pass records decisions;
the tracker is serialized at build completion.

Dependencies:
- Standard library only (datetime, typing)

Security Relevance:
Without tracking, there is no way to know which protections were
skipped and why. PipelineTracker preserves the rationale for skips,
enabling post-hoc analysis of coverage gaps.

Maintenance Notes:
- Thread-safe concerns: if protection passes run in parallel, the
  tracker MUST be protected by a lock (currently not thread-safe).
- The _serialize_val recursive helper handles nested dicts/lists
  but may stack-overflow on deeply nested data.
"""

from __future__ import annotations

import datetime
import hashlib
import os
from typing import Dict, Optional


class PipelineTracker:
    """
    Real-time audit trail for protection pipeline decisions.

    Each protection pass calls record_protection() or record_skip()
    as it runs, enabling the CoverageMap to include skip reasons and
    per-protection function lists.
    """

    def __init__(self):
        self._state: Dict[str, dict] = {}
        self._global_summary: Dict[str, list] = {}
        self._created_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    def record_protection(self, function_name: str, protection_name: str, details: Optional[Dict] = None, source=None, evidence_hash: Optional[str] = None, evidence: Optional[Dict] = None):
        """
        Record a protection application only with transformation evidence.

        ``evidence`` must contain either ``before``/``after`` content (bytes or
        text) or ``before_path``/``after_path`` artifact snapshots. The tracker
        re-computes both SHA-256 digests and requires them to differ; optional
        legacy ``evidence_hash`` is accepted only as the recomputed after-hash.
        Bare recordings are not truth: they are converted to an unverified skip
        and the function is not counted as protected. Returns True only when
        the application was accepted.
        """
        evidence_record = validate_transformation_evidence(evidence, evidence_hash)
        if evidence_record is None:
            self.record_skip(
                function_name, protection_name,
                "recorded application rejected: missing or invalid transformation evidence")
            state = self._state[function_name]
            state.setdefault("details", {})[protection_name] = {
                "evidence_status": "rejected",
                "evidence_error": "missing, identical, malformed, or hash-mismatched before/after evidence",
            }
            return False
        if function_name not in self._state:
            self._state[function_name] = {
                "applied": [],
                "skipped": {},
                "details": {},
                "sources": {},
            }
        state = self._state[function_name]
        state.setdefault("sources", {})
        if protection_name not in state["applied"]:
            state["applied"].append(protection_name)
            state["sources"][protection_name] = source
        state["skipped"].pop(protection_name, None)
        merged_details = dict(details or {})
        merged_details["transformation_evidence"] = evidence_record
        merged_details["evidence_status"] = "verified-transformation"
        state["details"][protection_name] = merged_details
        if protection_name not in self._global_summary:
            self._global_summary[protection_name] = []
        if function_name not in self._global_summary[protection_name]:
            self._global_summary[protection_name].append(function_name)
        return True

    def record_skip(self, function_name: str, protection_name: str, reason: str):
        """
        Record that a protection was skipped for a function.

        Stores the skip reason so the coverage map can explain
        why a function lacks a particular protection.
        """
        if function_name not in self._state:
            self._state[function_name] = {
                "applied": [],
                "skipped": {},
                "details": {},
                "sources": {},
            }
        self._state[function_name]["skipped"][protection_name] = reason

    def get_function_state(self, function_name: str) -> dict:
        """
        Return the recorded state for a function.

        Returns a dict with keys 'applied', 'skipped', 'details'.
        If no recordings exist, returns an empty state.
        """
        return self._state.get(function_name, {
            "applied": [],
            "skipped": {},
            "details": {},
        })

    def get_summary(self) -> dict:
        """
        Return a high-level summary of all recorded protections.

        Includes total function count, per-protection coverage
        ratios, total recordings, and total skips.
        """
        total_functions = len(self._state)
        per_protection = {}
        for pname, funcs in self._global_summary.items():
            per_protection[pname] = {
                "functions_covered": len(funcs),
                "coverage_ratio": len(funcs) / total_functions if total_functions > 0 else 0.0,
            }
        return {
            "total_functions": total_functions,
            "protections_applied": list(self._global_summary.keys()),
            "per_protection": per_protection,
            "total_recordings": sum(len(v["applied"]) for v in self._state.values()),
            "total_skips": sum(len(v["skipped"]) for v in self._state.values()),
        }

    def to_dict(self) -> dict:
        """
        Serialize the full tracker state to a JSON-compatible dict.
        """
        return {
            "created_at": self._created_at,
            "functions": {
                fname: {
                    "applied": list(state["applied"]),
                    "skipped": dict(state["skipped"]),
                    "details": {k: _serialize_val(v) for k, v in state["details"].items()},
                }
                for fname, state in self._state.items()
            },
            "summary": self.get_summary(),
        }


def validate_transformation_evidence(evidence, evidence_hash=None):
    """Validate and summarize before/after transformation evidence.

    The tracker recomputes digests from supplied content or artifact files;
    caller-supplied hashes alone are never accepted as proof. Files are capped
    at 64 MiB so evidence validation cannot become an unbounded read.
    """
    if not isinstance(evidence, dict):
        return None

    def _content(value):
        if isinstance(value, bytes):
            return value
        if isinstance(value, str):
            return value.encode("utf-8")
        return None

    before = after = None
    kind = ""
    if "before" in evidence and "after" in evidence:
        before = _content(evidence.get("before"))
        after = _content(evidence.get("after"))
        kind = "content_diff"
    elif "before_path" in evidence and "after_path" in evidence:
        try:
            paths = [os.fspath(evidence.get("before_path")),
                     os.fspath(evidence.get("after_path"))]
            if any(not os.path.isfile(path) or os.path.getsize(path) > 64 * 1024 * 1024
                   for path in paths):
                return None
            with open(paths[0], "rb") as handle:
                before = handle.read()
            with open(paths[1], "rb") as handle:
                after = handle.read()
            kind = "artifact_diff"
        except (OSError, TypeError, ValueError):
            return None
    if before is None or after is None or before == after:
        return None
    before_hash = hashlib.sha256(before).hexdigest()
    after_hash = hashlib.sha256(after).hexdigest()
    if evidence_hash is not None and str(evidence_hash) != after_hash:
        return None
    return {
        "kind": kind,
        "verification": "sha256-recomputed",
        "before_sha256": before_hash,
        "after_sha256": after_hash,
        "before_bytes": len(before),
        "after_bytes": len(after),
    }


def _serialize_val(v):
    """
    Recursively serialize a value to a JSON-safe type.
    Dicts, lists, primitives pass through; everything else becomes str.
    """
    if isinstance(v, dict):
        return {k: _serialize_val(v2) for k, v2 in v.items()}
    if isinstance(v, list):
        return [_serialize_val(x) for x in v]
    if isinstance(v, (str, int, float, bool)):
        return v
    return str(v)
