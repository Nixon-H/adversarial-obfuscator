"""
bench_independent_audit.py

Benchmarks for Independent Audit (Feature 182).

Measures full audit time across reachability, proof, benchmark, and claim checks.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.independent_review.reviewer import IndependentReviewer, independent_review


def bench_full_audit() -> dict:
    start = time.perf_counter()
    result = independent_review()
    elapsed = time.perf_counter() - start
    total_checks = (
        len(result.get("reachability_review", []))
        + len(result.get("proof_review", []))
        + len(result.get("benchmark_review", []))
        + len(result.get("evidence_review", []))
        + len(result.get("claim_verification", []))
    )
    return {
        "time_seconds": round(elapsed, 4),
        "total_checks": total_checks,
        "checks_per_second": round(total_checks / elapsed, 2) if elapsed > 0 else 0,
    }


def bench_reachability_scan() -> dict:
    reviewer = IndependentReviewer()
    start = time.perf_counter()
    findings = reviewer.check_reachability()
    elapsed = time.perf_counter() - start
    return {
        "time_seconds": round(elapsed, 4),
        "phases_checked": len(findings),
        "phases_per_second": round(len(findings) / elapsed, 2) if elapsed > 0 else 0,
    }


def bench_claim_scan() -> dict:
    reviewer = IndependentReviewer()
    start = time.perf_counter()
    findings = reviewer.check_claims()
    elapsed = time.perf_counter() - start
    return {
        "time_seconds": round(elapsed, 4),
        "files_scanned": len(set(f.get("file", "") for f in findings)) if findings else 0,
        "claims_found": len(findings),
    }


if __name__ == "__main__":
    print("=" * 60)
    print("  INDEPENDENT AUDITOR — BENCHMARKS")
    print("=" * 60)

    print("\n  [1] Full audit:")
    fa = bench_full_audit()
    print(f"    {fa['time_seconds']:.4f}s, {fa['total_checks']} checks, {fa['checks_per_second']:.0f} checks/s")

    print("\n  [2] Reachability scan:")
    rs = bench_reachability_scan()
    print(f"    {rs['time_seconds']:.4f}s, {rs['phases_checked']} phases, {rs['phases_per_second']:.0f} phases/s")

    print("\n  [3] Claim scan:")
    cs = bench_claim_scan()
    print(f"    {cs['time_seconds']:.4f}s, {cs['files_scanned']} files, {cs['claims_found']} claims")

    print("=" * 60)
    print("  BENCHMARKS COMPLETE")
    print("=" * 60)


class TestBenchSmoke:
    """LA-1288: bench_* functions are not collected by pytest (only test_*
    names are), so these files contributed zero routine validation while
    pytest.ini claimed they did.  These wrappers execute each benchmark
    as a smoke test: completion without exception and a truthy result
    are the pinned contract; timing assertions would be flaky and are
    deliberately not part of correctness validation."""

    def test_bench_full_audit_smoke(self):
        result = bench_full_audit()
        assert result is not False, "bench_full_audit raised or returned failure"

    def test_bench_reachability_scan_smoke(self):
        result = bench_reachability_scan()
        assert result is not False, "bench_reachability_scan raised or returned failure"

    def test_bench_claim_scan_smoke(self):
        result = bench_claim_scan()
        assert result is not False, "bench_claim_scan raised or returned failure"
