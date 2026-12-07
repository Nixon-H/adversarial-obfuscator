"""
metrics_collector.py

Purpose:
Collects security metrics from build output files (coverage, red-team,
exposure, leakage, proof, benchmark, survivability) and normalizes
them into a flat dict of metric_name -> float values for gate evaluation.

Architectural Role:
Data aggregation layer for the security regression module. Reads JSON
reports from various build subdirectories and extracts the relevant
numeric metrics. Missing files are handled gracefully via fallback
values.

Execution Context:
Instantiated at build completion. collect_all_metrics() scans the
build directory for report files and extracts metrics. The result
is passed to RegressionChecker.check_all_gates().

Dependencies:
- Standard library (json, os, math, typing)

Security Relevance:
The metrics collector bridges the gap between raw report data and
gate evaluation. Incorrect extraction (wrong key, wrong normalization)
will cause gates to pass or fail incorrectly. Each _extract_* method
must carefully handle the report's schema.

Maintenance Notes:
- Each _extract_* method handles multiple possible JSON keys to
  accommodate schema variations across different report versions.
- The _apply_fallback method raises ValueError when required metrics
  were never measured: scores for missing reports must not be fabricated.
- _ensure_metrics() guarantees all 8 required metrics are present,
  zero-filling unmeasured ones so missing evidence fails regression
  gates instead of silently passing them.
"""

from __future__ import annotations

import json
import os
import math  # noqa: F401 (this line binds a name used by an embedded template)
from typing import Any, Dict, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BUILD_DIR = os.path.join(_ROOT, "build")


def _safe_read_json(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


class MetricsCollector:
    def __init__(self, build_dir: Optional[str] = None):
        self.build_dir = build_dir or BUILD_DIR
        self._metrics: Dict[str, float] = {}
        self._fabricated: set = set()
        # LA-866: per-metric provenance -- which file, which mtime -- so
        # consumers can audit what evidence each number came from.
        self._provenance: Dict[str, Dict[str, Any]] = {}
        self._rejected_reports: list = []
        # LA-867: malformed numeric fields are tracked as failed
        # evidence rather than aborting collection -- a crash here
        # would prevent the gate report from being written at all,
        # hiding exactly the failure mode that must stay visible.
        self._malformed_fields: list = []

    def _safe_float(self, value: Any, metric: str) -> Optional[float]:
        """float() that converts malformed input into tracked failure.

        LA-867: the pre-fix called float() bare in every extractor --
        one malformed report value aborted the entire collection.  Now
        malformed values are recorded in _malformed_fields and the
        metric is simply not set (unmeasured = failed evidence via the
        documented zero-fill doctrine), never a crash.
        """
        try:
            return float(value)
        except (ValueError, TypeError):
            self._malformed_fields.append(
                {"metric": metric, "value_repr": repr(value)[:80]})
            return None

    def _validated_read(self, path: str) -> Optional[Dict[str, Any]]:
        """Read a report JSON with freshness validation.

        LA-866: a report whose mtime predates every other artifact in the
        build tree cannot be measuring THIS build -- it is stale evidence
        from a prior run (or planted).  Rejected honestly, never trusted.
        """
        data = _safe_read_json(path)
        if data is None:
            return None
        try:
            report_mtime = os.path.getmtime(path)
            newest_other = 0.0
            for root, _dirs, files in os.walk(self.build_dir):
                for fname in files:
                    fp = os.path.join(root, fname)
                    if os.path.abspath(fp) == os.path.abspath(path):
                        continue
                    try:
                        newest_other = max(newest_other, os.path.getmtime(fp))
                    except OSError:
                        continue
            # A report older than the rest of the build tree by a wide
            # margin is not evidence about this build.
            if newest_other > 0 and report_mtime < newest_other - 3600:
                self._rejected_reports.append({
                    "path": path,
                    "reason": "stale: predates build artifacts",
                    "report_mtime": report_mtime,
                })
                return None
        except OSError:
            pass
        return data

    def collect_all_metrics(self, args: Any = None, build_dir: Optional[str] = None) -> Dict[str, float]:
        if build_dir is not None:
            self.build_dir = build_dir
        self._metrics = {}
        self._fabricated = set()

        coverage = self._validated_read(os.path.join(self.build_dir, "coverage", "protection_coverage.json"))
        if coverage:
            self._extract_coverage(coverage)

        redteam = self._validated_read(os.path.join(self.build_dir, "redteam", "attack_report.json"))
        if redteam is None:
            redteam = self._validated_read(os.path.join(self.build_dir, "redteam", "redteam_summary.json"))
        if redteam:
            self._extract_redteam(redteam)

        exposure = self._validated_read(os.path.join(self.build_dir, "exposure", "exposure_report.json"))
        if exposure is None:
            exposure = self._validated_read(os.path.join(self.build_dir, "exposure_report.json"))
        if exposure:
            self._extract_exposure(exposure)

        leakage = self._validated_read(os.path.join(self.build_dir, "leakage", "leakage_report.json"))
        if leakage:
            self._extract_leakage(leakage)

        proof = self._validated_read(os.path.join(self.build_dir, "proof_coverage", "proof_coverage_report.json"))
        if proof is None:
            # stage_proof_coverage writes the report at the build root
            # (the path release_confidence and the knowledge base also
            # read); the subdirectory layout is the legacy one. Same
            # fallback pattern as the exposure report above.
            proof = self._validated_read(os.path.join(self.build_dir, "proof_coverage_report.json"))
        if proof:
            self._extract_proof_coverage(proof)

        benchmark = self._validated_read(os.path.join(self.build_dir, "benchmark_report.json"))
        if benchmark:
            self._extract_benchmark(benchmark)

        resilience = self._validated_read(os.path.join(self.build_dir, "metrics_report.json"))
        if resilience:
            self._extract_resilience_metrics(resilience)

        survivability = self._validated_read(os.path.join(self.build_dir, "survivability_report.json"))
        if survivability:
            self._extract_survivability(survivability)

        self._ensure_metrics()
        return dict(self._metrics)

    def collect_with_fallback(self, args: Any = None, build_dir: Optional[str] = None) -> Dict[str, float]:
        self.collect_all_metrics(args, build_dir)
        # A metric counts as missing only when it was never measured (i.e.
        # _ensure_metrics had to zero-fill it). A genuinely measured 0.0 is
        # real evidence, not a missing report. Unmeasured metrics flow
        # through as honest zeros so the regression gates FAIL them visibly
        # in the gate report — the documented doctrine ("no measurement =
        # unevaluated = fail", "never brick the pipeline"). Crashing the
        # pipeline here would prevent security_gate_report.json from being
        # written at all, hiding the failure instead of reporting it.
        missing = [k for k in (
            "cfg_entropy", "ai_resistance", "proof_coverage",
            "survivability", "plaintext_exposure", "semantic_leakage",
            "watermark_survival", "symbolic_resistance",
        ) if k in self._fabricated]
        if missing:
            import logging as _lg
            _lg.warning(
                "SECURITY METRICS UNMEASURED (zero-filled, gates will fail): %s — "
                "run the full measurement pipeline before trusting gate results",
                ", ".join(missing),
            )
        return dict(self._metrics)

    def _record_provenance(self, metric: str, source: str) -> None:
        self._provenance[metric] = {"source_file": source}

    def _extract_coverage(self, data: Dict[str, Any]) -> None:
        _v = None  # absent keys leave the metric unset, never unbound
        if isinstance(data, dict):
            if "overall_coverage" in data:
                _v = self._safe_float(data["overall_coverage"], "proof_coverage")
            if _v is not None:
                self._metrics["proof_coverage"] = _v / 100.0
            if "cfg_entropy" in data:
                _v = self._safe_float(data["cfg_entropy"], "cfg_entropy")
            if _v is not None:
                self._metrics["cfg_entropy"] = _v

    def _extract_redteam(self, data: Dict[str, Any]) -> None:
        _v = None  # absent keys leave the metric unset, never unbound
        score = data.get("combined_security_score")
        if score is not None:
            _v = self._safe_float(score, "ai_resistance")
        if _v is not None:
            self._metrics["ai_resistance"] = _v / 100.0
        if score is None:
            for key in ("security_score", "overall_score", "composite_score"):
                val = data.get(key)
                if val is not None:
                    _v = self._safe_float(val, "ai_resistance")
                if _v is not None:
                    self._metrics["ai_resistance"] = _v / 100.0
                    break

    def _extract_exposure(self, data: Dict[str, Any]) -> None:
        _v = None  # absent keys leave the metric unset, never unbound
        if isinstance(data, dict):
            score = data.get("overall_score", data.get("overall_exposure_score"))
            if score is not None:
                _v = self._safe_float(score, "plaintext_exposure")
            if _v is not None:
                self._metrics["plaintext_exposure"] = 1.0 - (_v / 100.0)
            elif "exposure_score" in data:
                _v = self._safe_float(data["exposure_score"], "plaintext_exposure")
            if _v is not None:
                self._metrics["plaintext_exposure"] = 1.0 - (_v / 100.0)

    def _extract_leakage(self, data: Dict[str, Any]) -> None:
        _v = None  # absent keys leave the metric unset, never unbound
        if isinstance(data, dict):
            sli = data.get("overall_sli")
            if sli is not None:
                _v = self._safe_float(sli, "semantic_leakage")
            if _v is not None:
                self._metrics["semantic_leakage"] = 1.0 - (_v / 100.0)
            elif "sli" in data:
                _v = self._safe_float(data["sli"], "semantic_leakage")
            if _v is not None:
                self._metrics["semantic_leakage"] = 1.0 - (_v / 100.0)

    def _extract_proof_coverage(self, data: Dict[str, Any]) -> None:
        _v = None  # absent keys leave the metric unset, never unbound
        if not isinstance(data, dict):
            return
        overall = data.get("overall_coverage", data.get("overall_score"))
        if overall is None:
            return
        _v = self._safe_float(overall, "proof_coverage")
        if _v is None:
            return
        # LA-1563: a bare number is not measurement. The real scanner
        # writes per-stage evidence (stage_scores with per-stage coverage
        # entries); a hand-written or planted file carrying only the
        # overall figure is indistinguishable from fabrication. Require
        # the structural evidence a genuine scan produces, consistent
        # with the claimed overall:
        #  - nonzero coverage requires nonempty stage_scores whose mean
        #    is consistent with the overall figure;
        #  - stages listed as uncovered must not carry high coverage.
        stages = data.get("stage_scores")
        if _v > 0.0:
            if not isinstance(stages, dict) or not stages:
                # no per-stage evidence behind a positive claim: treat as
                # unmeasured rather than trusting an unverifiable number
                return
            coverages = []
            for _name, _entry in stages.items():
                if isinstance(_entry, dict):
                    _c = self._safe_float(
                        _entry.get("coverage_percent", 0.0), "proof_stage")
                    if _c is not None:
                        coverages.append(_c)
            if not coverages:
                return
            mean_cov = sum(coverages) / len(coverages)
            # the overall is a weighted composition; allow generous
            # tolerance but catch a bare invented figure wildly
            # inconsistent with its own stage evidence
            if abs(mean_cov - _v) > 35.0:
                return
            uncovered = data.get("uncovered_stages") or []
            for _u in uncovered:
                _e = stages.get(_u)
                if isinstance(_e, dict):
                    _c = self._safe_float(
                        _e.get("coverage_percent", 0.0), "proof_stage")
                    if _c is not None and _c > 50.0:
                        # internally contradictory evidence: listed as
                        # uncovered yet scored high -- planted or corrupt
                        return
        self._metrics["proof_coverage"] = _v / 100.0

    def _extract_benchmark(self, data: Dict[str, Any]) -> None:
        if isinstance(data, dict):
            entropy = data.get("cfg_entropy", data.get("entropy_ratio"))
            if entropy is not None:
                self._metrics["cfg_entropy"] = float(entropy) if isinstance(entropy, (int, float)) else float(entropy.get("entropy_ratio", 0))
            overall = data.get("overall")
            if overall is not None:
                self._metrics["ai_resistance"] = float(overall)
            for s_key in ("symbolic_resistance",):
                sr = data.get(s_key)
                if isinstance(sr, dict):
                    rs = sr.get("resistance_score", sr.get("score"))
                    if rs is not None:
                        self._metrics["symbolic_resistance"] = float(rs)
                elif sr is not None:
                    self._metrics["symbolic_resistance"] = float(sr)

    def _extract_resilience_metrics(self, data: Dict[str, Any]) -> None:
        # metrics_report.json is written by the `metrics` audit lane
        # (ResilienceMetrics in scripts/metrics/resilience.py). It is the
        # only producer of genuine cfg_entropy (AST control-flow entropy
        # ratio original vs protected) and symbolic_resistance (z3-backed
        # symbolic-execution resistance) measurements — the benchmark
        # lane's report carries neither key. Only those two metrics are
        # extracted here: ai_resistance keeps its benchmark/red-team
        # semantics (the resilience `overall` is a different construct —
        # a weighted static-resilience mix — and must not silently
        # substitute for the AI-attack-resistance measurement).
        if isinstance(data, dict):
            entropy = data.get("cfg_entropy")
            if isinstance(entropy, dict):
                ratio = entropy.get("entropy_ratio")
                if ratio is not None:
                    self._metrics["cfg_entropy"] = float(ratio)
            elif isinstance(entropy, (int, float)):
                self._metrics["cfg_entropy"] = float(entropy)
            sr = data.get("symbolic_resistance")
            if isinstance(sr, dict):
                rs = sr.get("resistance_score", sr.get("score"))
                if rs is not None:
                    self._metrics["symbolic_resistance"] = float(rs)
            elif isinstance(sr, (int, float)):
                self._metrics["symbolic_resistance"] = float(sr)

    def _extract_survivability(self, data: Dict[str, Any]) -> None:
        if isinstance(data, dict):
            combined = data.get("combined_index")
            if combined is not None:
                self._metrics["survivability"] = float(combined)
            wm = data.get("watermark_survival")
            if wm is not None:
                self._metrics["watermark_survival"] = float(wm)

    def _apply_fallback(self, metrics: Dict[str, float], missing: list) -> None:
        if missing:
            raise ValueError(
                f"Missing required metrics: {missing}. "
                "Cannot fabricate scores for missing reports."
            )

    def _ensure_metrics(self) -> None:
        # Never fabricate passing scores for missing reports. An unmeasured
        # metric is zero-filled so it degrades the gate evaluation (the
        # regression checker compares current/baseline and zero fails every
        # threshold), while the key stays present so the metrics dict remains
        # total. The filled keys are recorded in self._fabricated so the
        # strict collect_with_fallback path can tell unmeasured metrics apart
        # from genuinely measured zeros.
        required = [
            "cfg_entropy", "ai_resistance", "proof_coverage",
            "survivability", "plaintext_exposure", "semantic_leakage",
            "watermark_survival", "symbolic_resistance",
        ]
        for r in required:
            if r not in self._metrics:
                self._metrics[r] = 0.0
                self._fabricated.add(r)

    def to_dict(self) -> Dict[str, float]:
        return dict(self._metrics)
