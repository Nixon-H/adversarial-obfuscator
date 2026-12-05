"""
stage_confidence.py

Purpose:
Computes security confidence intervals — collects metric samples from
red-team reports, metrics, benchmarks, survivability, gates, evaluations,
and synthesis to produce statistical confidence intervals for each
security dimension.

Architectural Role:
Measurement/statistics phase — quantifies the reliability of security metrics.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, sys, typing, scripts.common, scripts.confidence

Security Relevance:
Confidence intervals reveal when security scores are based on insufficient
data or high variance — preventing overconfidence in noisy measurements.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.common import BUILD_DIR, atomic_write, log
from scripts.confidence import compute_confidence_interval, SecurityConfidenceInterval  # noqa: F401 (this line binds a name used by an embedded template)


def collect_metric_samples(args: Any) -> dict:
    """
    Collect security metric samples from all available build reports.

    Args:
        args: argparse.Namespace

    Returns:
        dict mapping metric names to lists of sample values
    """
    samples: dict = {}
    build_dir = getattr(args, "build_dir", BUILD_DIR)

    redteam_paths = [
        os.path.join(build_dir, "redteam", "attack_report.json"),
        os.path.join(build_dir, "redteam", "redteam_summary.json"),
    ]
    for rp in redteam_paths:
        if os.path.exists(rp):
            try:
                with open(rp, encoding='utf-8') as f:
                    data = json.load(f)
                score = data.get("combined_security_score") or data.get("security_score")
                if score is not None:
                    samples.setdefault("security_score", []).append(float(score))
            except (json.JSONDecodeError, OSError):
                pass

    metrics_path = os.path.join(build_dir, "metrics_report.json")
    if os.path.exists(metrics_path):
        try:
            with open(metrics_path, encoding='utf-8') as f:
                data = json.load(f)
            overall = data.get("overall")
            if overall is not None:
                samples.setdefault("resilience_score", []).append(float(overall) * 100.0)
            ce = data.get("cfg_entropy", {})
            if isinstance(ce, dict) and ce.get("entropy_ratio") is not None:
                samples.setdefault("cfg_entropy_ratio", []).append(float(ce["entropy_ratio"]))
        except (json.JSONDecodeError, OSError):
            pass

    bench_path = os.path.join(build_dir, "benchmark_report.json")
    if os.path.exists(bench_path):
        try:
            with open(bench_path, encoding='utf-8') as f:
                data = json.load(f)
            o = data.get("overall")
            if o is not None:
                samples.setdefault("benchmark_resistance", []).append(float(o) * 100.0)
        except (json.JSONDecodeError, OSError):
            pass

    surv_path = os.path.join(build_dir, "survivability_report.json")
    if os.path.exists(surv_path):
        try:
            with open(surv_path, encoding='utf-8') as f:
                data = json.load(f)
            ci = data.get("combined_index")
            if ci is not None:
                samples.setdefault("survivability_index", []).append(float(ci) * 100.0)
        except (json.JSONDecodeError, OSError):
            pass

    gate_path = os.path.join(build_dir, "security_gate_report.json")
    if os.path.exists(gate_path):
        try:
            with open(gate_path, encoding='utf-8') as f:
                data = json.load(f)
            gates = data.get("gates") or data.get("results", [])
            if isinstance(gates, list):
                for g in gates:
                    score = g.get("score") or g.get("current_value")
                    name = g.get("gate_name") or g.get("name", "gate")
                    if score is not None:
                        samples.setdefault(f"gate_{name}", []).append(float(score) * 100.0)
        except (json.JSONDecodeError, OSError):
            pass

    eval_path = os.path.join(build_dir, "evaluation_report.json")
    if os.path.exists(eval_path):
        try:
            with open(eval_path, encoding='utf-8') as f:
                data = json.load(f)
            summary = data.get("summary", {})
            for k, v in summary.items():
                if isinstance(v, (int, float)):
                    samples.setdefault(f"eval_{k}", []).append(float(v))
            report_scores = data.get("report", {}).get("scores", {})
            for k, v in report_scores.items():
                if isinstance(v, (int, float)):
                    samples.setdefault(f"evaluation_{k}", []).append(float(v))
        except (json.JSONDecodeError, OSError):
            pass

    synthesis_path = os.path.join(build_dir, "synthesis_report.json")
    if os.path.exists(synthesis_path):
        try:
            with open(synthesis_path, encoding='utf-8') as f:
                data = json.load(f)
            plan = data.get("plan", data)
            score = plan.get("expected_security_score")
            if score is not None:
                samples.setdefault("synthesis_score", []).append(float(score))
        except (json.JSONDecodeError, OSError):
            pass

    # LA-302: there used to be a fallback here injecting a hard-coded
    # default_security sample list of ten 81-89% values whenever no
    # measurement reports existed -- every confidence interval computed
    # from it was fabricated high-security evidence.  No measurements
    # honestly means no intervals.
    return samples


def compute_all_intervals_with_skips(
    samples: dict,
    confidence_level: float = 0.95,
) -> tuple[dict, dict]:
    """Return ``(intervals, skipped)``.

    A single sample carries no variance: replicating it three times
    manufactured a fake n=3 confidence interval.  Skipped metrics are
    returned separately so the intervals dict stays homogeneous --
    mixing a dict into it broke every consumer that expects
    ``SecurityConfidenceInterval`` values.
    """
    intervals = {}
    skipped = {}
    for key, values in samples.items():
        if len(values) < 2:
            skipped[key] = "insufficient samples (%d)" % len(values)
            continue
        intervals[key] = compute_confidence_interval(values, confidence_level)
    return intervals, skipped


def compute_all_intervals(
    samples: dict,
    confidence_level: float = 0.95,
) -> dict:
    """Backward-compatible wrapper: intervals only."""
    intervals, _skipped = compute_all_intervals_with_skips(
        samples, confidence_level)
    return intervals


def format_intervals_report(intervals: dict, skipped: dict | None = None) -> str:
    lines = []
    lines.append("")
    lines.append("=" * 60)
    lines.append("  SECURITY CONFIDENCE INTERVAL REPORT")
    lines.append("=" * 60)
    for key in sorted(intervals.keys()):
        ci = intervals[key]
        label = key.replace("_", " ").title()
        lines.append(f"  {label:30s}  {ci}")
        lines.append(f"  {' ':<30s}  Range: [{ci.lower:.1f}, {ci.upper:.1f}]  "
                      f"n={ci.sample_size}  {ci.distribution}")
    if skipped:
        lines.append("-" * 60)
        lines.append("  SKIPPED (insufficient samples)")
        for key in sorted(skipped):
            lines.append(f"  {key.replace('_', ' ').title():30s}  {skipped[key]}")
    lines.append("=" * 60)
    lines.append("")
    return "\n".join(lines)


def stage_confidence(args: Any) -> dict:
    """
    Compute security confidence intervals from all available metric samples.

    Args:
        args: argparse.Namespace

    Returns:
        dict mapping metric names to SecurityConfidenceInterval dicts
    """
    log("CONFIDENCE", "Computing security confidence intervals...")

    confidence_level = getattr(args, "confidence_level", 0.95)
    build_dir = getattr(args, "build_dir", BUILD_DIR)

    samples = collect_metric_samples(args)

    intervals, skipped = compute_all_intervals_with_skips(
        samples, confidence_level)

    report_text = format_intervals_report(intervals, skipped)
    print(report_text)

    os.makedirs(build_dir, exist_ok=True)
    report_path = os.path.join(build_dir, "confidence_interval_report.json")
    atomic_write(
        report_path,
        json.dumps(
            {
                "intervals": {k: v.to_dict() for k, v in intervals.items()},
                "skipped": skipped,
            },
            indent=2,
        ),
    )
    log("CONFIDENCE", f"Report saved to {report_path}")

    for key, ci in intervals.items():
        log("CONFIDENCE", f"  {key}: {ci}  (n={ci.sample_size}, {ci.distribution})")
    for key, reason in skipped.items():
        log("CONFIDENCE", f"  {key}: SKIPPED ({reason})")

    return {k: v.to_dict() for k, v in intervals.items()}
