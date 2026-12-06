"""
false_confidence/detector.py — Focused auditing functions for false confidence (F173)

TWIN: scripts/claim_verifier/verifier.py (per-claim evidence scoring, F172) —
that module scores whether a claim has supporting evidence; this module
detects vacuous-pattern shapes (assert-nothing, 100-on-empty) in source,
tests, and benchmarks. Different signal; do not merge.

Purpose:
    Provides targeted scan functions (scan_source, scan_tests,
    scan_benchmarks, scan_all) that run a subset of false-confidence
    patterns relevant to a specific domain, plus deduplication and
    formatting utilities.

Architectural Role:
    Domain-specific audit layer on top of the generic FalseConfidenceDetector.
    Test-focused and benchmark-focused audits filter the pattern library.

Security Relevance:
    Enables CI/CD gates that reject PRs introducing false-confidence patterns
    in tests or benchmarks specifically.
"""

from __future__ import annotations

import os
import time
from typing import Dict, List, Set, Tuple

from .detector import ConfidencePattern, DetectionResult, FalseConfidenceDetector, KNOWN_PATTERNS


def scan_source(path: str) -> DetectionResult:
    """Run the full false-confidence scan on a source path (file or directory).

    LA-524: same-line duplicate matches inflated every count unless the
    caller remembered to invoke deduplicate_patterns separately -- the
    scan itself now deduplicates, since a duplicated finding is never
    evidence of anything twice.
    """
    detector = FalseConfidenceDetector(path)
    result = detector.scan_all()
    deduped = deduplicate_patterns(result.patterns_found)
    if len(deduped) != len(result.patterns_found):
        result.patterns_found = deduped
        result.total_count = len(deduped)
        result.critical_count = sum(1 for p in deduped if p.severity == "critical")
        result.major_count = sum(1 for p in deduped if p.severity == "major")
        result.minor_count = sum(1 for p in deduped if p.severity == "minor")
    return result


def scan_tests(path: str) -> DetectionResult:
    """Run a targeted false-confidence scan focused on test-specific patterns (empty test, skip, etc.)."""
    test_patterns = [
        p for p in KNOWN_PATTERNS
        if p.pattern_name in ("empty test", "skip test", "commented test", "TODO/FIXME")
    ]
    detector = FalseConfidenceDetector(path)
    matches: List[ConfidencePattern] = []
    for pat in test_patterns:
        matches.extend(detector.scan_for_pattern(pat))
    total = len(matches)
    critical = sum(1 for p in matches if p.severity == "critical")
    major = sum(1 for p in matches if p.severity == "major")
    minor = sum(1 for p in matches if p.severity == "minor")
    return DetectionResult(
        patterns_found=matches,
        total_count=total,
        critical_count=critical,
        major_count=major,
        minor_count=minor,
        scan_path=path,
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
    )


def scan_benchmarks(path: str) -> DetectionResult:
    """Run a targeted false-confidence scan focused on benchmark-specific patterns (hardcoded scores, empty benchmarks)."""
    bench_patterns = [
        p for p in KNOWN_PATTERNS
        if p.pattern_name in ("hardcoded benchmark", "empty benchmark", "hardcoded score")
    ]
    detector = FalseConfidenceDetector(path)
    matches: List[ConfidencePattern] = []
    for pat in bench_patterns:
        matches.extend(detector.scan_for_pattern(pat))
    total = len(matches)
    critical = sum(1 for p in matches if p.severity == "critical")
    major = sum(1 for p in matches if p.severity == "major")
    minor = sum(1 for p in matches if p.severity == "minor")
    return DetectionResult(
        patterns_found=matches,
        total_count=total,
        critical_count=critical,
        major_count=major,
        minor_count=minor,
        scan_path=path,
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
    )


def scan_all(paths: List[str]) -> Dict[str, DetectionResult]:
    """Audit multiple paths; results keyed by path.

    File paths are scanned themselves — not their parent directory. (The
    previous dirname() substitution scanned every sibling file and attributed
    the combined findings to the one file being audited.)
    """
    results: Dict[str, DetectionResult] = {}
    for path in paths:
        if os.path.isfile(path) or os.path.isdir(path):
            results[path] = scan_source(path)
        else:
            # LA-524: nonexistent paths used to vanish from the results
            # entirely -- the caller could not distinguish "scanned,
            # clean" from "never scanned at all".  Record the absence.
            results[path] = DetectionResult(
                patterns_found=[],
                total_count=0,
                critical_count=0,
                major_count=0,
                minor_count=0,
                scan_path=path,
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                scan_error="path does not exist",
            )
    return results


def deduplicate_patterns(results: List[ConfidencePattern]) -> List[ConfidencePattern]:
    """Remove duplicate ConfidencePattern entries based on (name, file, line) key."""
    seen: Set[Tuple[str, str, int]] = set()
    deduped: List[ConfidencePattern] = []
    for p in results:
        key = (p.pattern_name, p.file_match or "", p.line_number or 0)
        if key not in seen:
            seen.add(key)
            deduped.append(p)
    return deduped


def format_report(result: DetectionResult) -> str:
    """Format a DetectionResult into a human-readable audit report string."""
    lines: list[str] = []
    lines.append("=" * 72)
    lines.append("  FALSE CONFIDENCE AUDIT REPORT")
    lines.append("=" * 72)
    lines.append(f"  Scan path:  {result.scan_path}")
    lines.append(f"  Timestamp:  {result.timestamp}")
    lines.append(f"  Total:      {result.total_count}")
    lines.append(f"  Critical:   {result.critical_count}")
    lines.append(f"  Major:      {result.major_count}")
    lines.append(f"  Minor:      {result.minor_count}")
    lines.append("=" * 72)

    for severity, label, color in [("critical", "CRITICAL", "!"), ("major", "MAJOR", "*"), ("minor", "MINOR", "-")]:
        group = [p for p in result.patterns_found if p.severity == severity]
        if not group:
            continue
        lines.append(f"\n  [{label}]")
        lines.append("  " + "-" * 68)
        for p in group:
            relpath = os.path.relpath(p.file_match, result.scan_path) if p.file_match else "?"
            lines.append(f"  {color} {p.pattern_name:28s}  {relpath}:{p.line_number or '?'}")
            lines.append(f"    {p.description}")
            lines.append(f"    Fix: {p.suggested_fix}")
            lines.append("")

    lines.append("=" * 72)
    return "\n".join(lines)


def generate_report(path: str) -> DetectionResult:
    """Convenience: run a full false-confidence audit on a path and return the result."""
    return scan_source(path)
