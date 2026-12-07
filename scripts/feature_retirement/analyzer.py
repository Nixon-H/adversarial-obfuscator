"""
feature_retirement/analyzer.py — Feature Retirement analysis engine (F176)

Purpose:
    For each feature in the feature map, computes effectiveness, overhead, and
    survivability scores. Combines them into an overall score and maps to a
    RetirementStatus recommendation (KEEP / MONITOR / OPTIMIZE / DEPRECATE).

Architectural Role:
    Analysis engine. Consumed by the __init__ convenience layer and the
    Self-Audit Agent (F180) for lifecycle recommendations.

Security Relevance:
    Systematic retirement prevents "bit rot" in the protection surface:
    features that are no longer effective impose overhead without benefit.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.reachability.feature_map import ALL_FEATURES


class RetirementStatus(Enum):
    """Recommended action for a feature based on retirement analysis."""
    DEPRECATE = "DEPRECATE"
    MONITOR = "MONITOR"
    KEEP = "KEEP"
    OPTIMIZE = "OPTIMIZE"


@dataclass
class RetirementAssessment:
    """Per-feature retirement assessment.

    Attributes:
        feature_name: Feature identifier.
        effectiveness_score: 0-1 — how effective the protection is.
        overhead_score: 0-1 — how costly (higher = more expensive).
        survivability_score: 0-1 — how many integration links exist.
        overall_score: Composite (40 % effectiveness + 35 % survivability - 25 % overhead).
        recommendation: KEEP / MONITOR / OPTIMIZE / DEPRECATE.
        reason: Human-readable justification.
        has_tests / has_runtime / has_implementation / cli_flag_present / stage_present: Integration flags.
    """

    feature_name: str
    effectiveness_score: float
    overhead_score: float
    survivability_score: float
    overall_score: float
    recommendation: RetirementStatus
    reason: str
    has_tests: bool = False
    has_runtime: bool = False
    has_implementation: bool = False
    cli_flag_present: bool = False
    stage_present: bool = False
    # LA-1494 evidence labels: integration metadata alone can describe wiring,
    # never measured protection value.  A recommendation is authoritative only
    # when attack-resistance, execution, and performance-cost measurements all
    # came in through the explicit measured-evidence channel.
    evidence_basis: str = "integration-proxy"
    evidence_complete: bool = False
    evidence_capped: bool = True
    recommendation_authoritative: bool = False


@dataclass
class RetirementReport:
    """Aggregate retirement report across all features.

    Attributes:
        assessments: Feature-name → RetirementAssessment mapping.
        deprecate_count / monitor_count / keep_count / optimize_count: Counts.
        total_features: Number of features assessed.
        timestamp: ISO-8601 generation timestamp.
    """

    assessments: Dict[str, RetirementAssessment]
    deprecate_count: int
    monitor_count: int
    keep_count: int
    optimize_count: int
    total_features: int
    timestamp: str
    measured_complete_count: int = 0
    measured_partial_count: int = 0
    integration_proxy_count: int = 0
    authoritative_recommendation_count: int = 0

    def to_dict(self) -> dict:
        """Serialize the report to a plain dict for JSON export."""
        return {
            "timestamp": self.timestamp,
            "total_features": self.total_features,
            "deprecate_count": self.deprecate_count,
            "monitor_count": self.monitor_count,
            "keep_count": self.keep_count,
            "optimize_count": self.optimize_count,
            "measured_complete_count": self.measured_complete_count,
            "measured_partial_count": self.measured_partial_count,
            "integration_proxy_count": self.integration_proxy_count,
            "authoritative_recommendation_count": self.authoritative_recommendation_count,
            "assessments": {
                name: {
                    "feature_name": a.feature_name,
                    "effectiveness_score": a.effectiveness_score,
                    "overhead_score": a.overhead_score,
                    "survivability_score": a.survivability_score,
                    "overall_score": a.overall_score,
                    "recommendation": a.recommendation.value,
                    "reason": a.reason,
                    "has_tests": a.has_tests,
                    "has_runtime": a.has_runtime,
                    "has_implementation": a.has_implementation,
                    "cli_flag_present": a.cli_flag_present,
                    "stage_present": a.stage_present,
                    "evidence_basis": a.evidence_basis,
                    "evidence_complete": a.evidence_complete,
                    "evidence_capped": a.evidence_capped,
                    "recommendation_authoritative": a.recommendation_authoritative,
                }
                for name, a in self.assessments.items()
            },
        }


class RetirementAnalyzer:
    """Analyzes feature effectiveness, overhead, and survivability for retirement decisions.

    Uses keyword-based classification for effectiveness tiers, weighted scoring
    for overhead and survivability, and a heuristic rule set for the final
    RetirementStatus recommendation.
    """

    def __init__(self, feature_map: Optional[Dict[str, dict]] = None,
                 measured_evidence: Optional[Dict[str, dict]] = None):
        self.feature_map = feature_map or ALL_FEATURES
        unknown_features = sorted(set(measured_evidence or {}) - set(self.feature_map))
        if unknown_features:
            raise KeyError(
                "measured evidence supplied for unknown features: %s"
                % ", ".join(unknown_features))
        self.measured_evidence = dict(measured_evidence or {})
        # Eager validation keeps malformed evidence from becoming a
        # feature-specific recommendation later.
        for feature, measured in self.measured_evidence.items():
            self._validated_measured(measured)
        self._tests_dir: str = os.path.join(_ROOT, "tests")
        self._runtime_dir: str = os.path.join(_ROOT, "runtime", "src")
        self._scripts_dir: str = os.path.join(_ROOT, "scripts")

    def classify_feature_type(self, feature_name: str) -> str:
        """LA-529: effectiveness can NOT be classified from feature-name
        keywords.  The pre-fix assigned high/medium/low tiers by substring
        matches -- a feature named with 'encrypt' or 'key' was 'effective'
        with zero protection evidence inspected, and retirement decisions
        (what protection to REMOVE) consumed those fabrications.  Absent
        measured evidence the honest answer is always unmeasured."""
        return "unmeasured"

    _MEASURED_KEYS = frozenset({
        "attack_resistance", "execution_evidence", "performance_cost",
    })

    @staticmethod
    def _measured_unit(measured: dict, key: str) -> Optional[float]:
        """Validate one normalized measured input.

        Measured evidence enters only through this explicit channel.  Values
        are normalized unit scores: 1.0 means successful resistance/execution
        or maximum measured cost depending on the key.  Rejecting malformed
        values is deliberate -- silently clamping fabricated measurements
        would recreate the false-confidence bookkeeping this channel removes.
        """
        value = measured.get(key)
        if value is None:
            return None
        if isinstance(value, bool):
            value = 1.0 if value else 0.0
        if not isinstance(value, (int, float)):
            raise TypeError("measured[%r] must be a normalized number in [0, 1]" % key)
        value = float(value)
        if not 0.0 <= value <= 1.0:
            raise ValueError("measured[%r] outside [0, 1]: %r" % (key, value))
        return value

    @classmethod
    def _validated_measured(cls, measured: Optional[dict]) -> dict:
        if measured is None:
            return {}
        if not isinstance(measured, dict):
            raise TypeError("measured evidence must be a dict")
        unknown = sorted(set(measured) - cls._MEASURED_KEYS)
        if unknown:
            raise ValueError("unknown measured evidence keys: %s" % ", ".join(unknown))
        return {
            key: cls._measured_unit(measured, key)
            for key in cls._MEASURED_KEYS
        }

    def compute_effectiveness(self, feature_name: str, info: dict,
                              measured: Optional[dict] = None) -> float:
        """Score 0-1: measured protection when supplied, wiring otherwise.

        LA-1494: attack resistance is the only evidence that can measure
        protection effectiveness, and it is meaningful only to the extent the
        protected artifact actually executed.  Without those explicit measured
        inputs this score remains integration-completeness evidence (LA-529),
        never inferred protection.  A measured attack result without complete
        execution evidence is capped at 0.5 because an unexecuted artifact
        cannot have demonstrated protection in the measured lane.
        """
        evidence = self._validated_measured(measured)
        attack = evidence.get("attack_resistance")
        execution = evidence.get("execution_evidence")
        if attack is not None:
            if execution is None:
                return round(min(attack, 0.5), 4)
            return round(attack * execution, 4)
        base_map = {"high": 0.80, "medium": 0.55, "low": 0.25, "unmeasured": 0.0}
        base = base_map.get(self.classify_feature_type(feature_name), 0.0)
        bonus = 0.0
        if info.get("cli_flag"):
            bonus += 0.05
        if info.get("stage_name"):
            bonus += 0.05
        if info.get("impl_module"):
            bonus += 0.05
        if info.get("runtime_file"):
            bonus += 0.05
        if info.get("test_file"):
            bonus += 0.05
        return min(base + bonus, 1.0)

    def compute_overhead(self, feature_name: str, info: dict,
                         measured: Optional[dict] = None) -> float:
        """Integration-surface proxy 0-1 -- NOT a measured cost.

        LA-530: the pre-fix inferred runtime cost from name and path
        keywords (a module path containing 'vm' or 'encrypt' added cost
        evidence) with no runtime, size, memory, latency, or complexity
        measurement anywhere.  What honestly remains: the feature's
        integration surface -- how much machinery must ship with it --
        as a metadata heuristic.  Consumers must not read this as
        measured overhead unless normalized measured.performance_cost was
        explicitly supplied (LA-1494)."""
        evidence = self._validated_measured(measured)
        performance_cost = evidence.get("performance_cost")
        if performance_cost is not None:
            return performance_cost
        base = 0.30
        if info.get("runtime_file"):
            base += 0.25
        if info.get("impl_module"):
            impl = info["impl_module"]
            if "phase" in impl or "scripts" in impl:
                base += 0.05
        if info.get("test_file"):
            base -= 0.05
        # LA-530: no name-keywords contribute cost evidence -- a feature
        # named 'vm' is not measurably costly because of its name.
        return min(max(base, 0.05), 1.0)

    def compute_survivability(self, feature_name: str, info: dict) -> float:
        """Score 0-1: how many integration links exist (CLI, phase, impl, runtime, tests) and whether files exist on disk."""
        base = 0.20
        links = 0
        if info.get("cli_flag"):
            links += 1
        if info.get("stage_name"):
            links += 1
        if info.get("impl_module"):
            links += 1
        if info.get("runtime_file"):
            links += 1
        if info.get("test_file"):
            links += 1
        base += links * 0.12
        if info.get("test_file"):
            base += 0.10
            test_path = os.path.join(self._tests_dir, info["test_file"])
            if os.path.exists(test_path):
                base += 0.05
        if info.get("runtime_file"):
            runtime_path = os.path.join(self._runtime_dir, info["runtime_file"])
            if os.path.exists(runtime_path):
                base += 0.05
        return min(base, 1.0)

    def _find_test_file(self, feature_name: str, info: dict) -> bool:
        """Check if a test file exists for this feature, by explicit name or slug matching."""
        explicit = info.get("test_file")
        if explicit:
            return os.path.exists(os.path.join(self._tests_dir, explicit))
        slug = feature_name.replace("_", "").lower()
        if os.path.isdir(self._tests_dir):
            for fname in os.listdir(self._tests_dir):
                if fname.endswith(".py") and fname.startswith("test_"):
                    base = fname.replace("test_", "").replace(".py", "").replace("_", "").lower()
                    if slug in base or base in slug:
                        return True
        return False

    def _find_runtime_file(self, feature_name: str, info: dict) -> bool:
        """Check if a runtime file exists for this feature, by explicit name or slug matching."""
        explicit = info.get("runtime_file")
        if explicit:
            return os.path.exists(os.path.join(self._runtime_dir, explicit))
        slug = feature_name.replace("_", "").lower()
        if os.path.isdir(self._runtime_dir):
            for fname in os.listdir(self._runtime_dir):
                if fname.endswith(".rs"):
                    base = fname.replace(".rs", "").replace("_", "").lower()
                    if slug in base or base in slug:
                        return True
        return False

    def _find_implementation(self, feature_name: str, info: dict) -> bool:
        """Check if the implementation module file exists, resolving both relative and scripts-prefixed paths."""
        impl_module = info.get("impl_module")
        if not impl_module:
            return False
        module_path = impl_module.replace(".", "/") + ".py"
        full_path = os.path.join(_ROOT, module_path)
        if os.path.exists(full_path):
            return True
        alt = os.path.join(_ROOT, "scripts", module_path.replace("scripts/", ""))
        if os.path.exists(alt):
            return True
        return False

    def assess_feature(self, feature_name: str,
                       measured: Optional[dict] = None) -> RetirementAssessment:
        """Full retirement assessment for a single feature.

        ``measured`` is the explicit normalized evidence channel:
        ``attack_resistance``, ``execution_evidence``, and
        ``performance_cost`` in [0, 1].  Integration metadata alone remains
        useful bookkeeping but is capped, labelled non-authoritative, and can
        never justify deprecation (LA-1494).
        """
        # LA-532: unknown feature names used to sail through with an
        # empty metadata dict and still receive numerical effectiveness/
        # overhead/survivability scores plus a KEEP/MONITOR/DEPRECATE
        # verdict -- a full retirement assessment of a feature that does
        # not exist.  Refuse: the analyzer cannot assess what it does
        # not know.
        if feature_name not in self.feature_map:
            raise KeyError(
                "assess_feature: unknown feature %r -- no metadata, no "
                "verdict. Known features: %d entries in feature_map"
                % (feature_name, len(self.feature_map)))
        info = self.feature_map.get(feature_name, {})
        if measured is None:
            measured = self.measured_evidence.get(feature_name)
        evidence = self._validated_measured(measured)
        effectiveness = self.compute_effectiveness(feature_name, info, measured=evidence)
        overhead = self.compute_overhead(feature_name, info, measured=evidence)
        survivability = self.compute_survivability(feature_name, info)
        attack_measured = evidence.get("attack_resistance") is not None
        execution_measured = evidence.get("execution_evidence") is not None
        cost_measured = evidence.get("performance_cost") is not None
        measured_count = sum((attack_measured, execution_measured, cost_measured))
        evidence_complete = measured_count == 3
        if evidence_complete:
            evidence_basis = "measured-complete"
        elif measured_count:
            evidence_basis = "measured-partial"
        else:
            evidence_basis = "integration-proxy"
        execution_strength = evidence.get("execution_evidence") or 0.0
        # Anything short of full execution evidence leaves the measured
        # attack result capped: partial execution cannot authoritatively
        # establish either protection or ineffectiveness.
        evidence_capped = (not evidence_complete) or execution_strength < 1.0
        recommendation_authoritative = evidence_complete and execution_strength == 1.0

        has_tests = self._find_test_file(feature_name, info)
        has_runtime = self._find_runtime_file(feature_name, info)
        has_implementation = self._find_implementation(feature_name, info)
        cli_flag_present = info.get("cli_flag") is not None
        stage_present = info.get("stage_name") is not None

        overall = 0.40 * effectiveness + 0.35 * survivability - 0.25 * overhead
        overall = max(min(overall, 1.0), 0.0)

        # LA-529: effectiveness here is integration-completeness only --
        # protection effectiveness is UNMEASURED.  Deprecating a
        # protection because its effectiveness evidence is absent would
        # repeat the fabrication in reverse: absence of measurement is
        # not evidence of absence of protection.  Deprecation requires
        # positive evidence (measured ineffectiveness), which this
        # analyzer does not possess; unmeasured features can at most be
        # monitored.
        # LA-1494: deprecation is an affirmative removal decision.  It needs
        # complete measured evidence and measured ineffectiveness -- never an
        # empty/default integration proxy.  Partial measurements can raise or
        # lower the descriptive scores, but their recommendations remain
        # explicitly non-authoritative and cannot cross the deprecation gate.
        measured_ineffectiveness = (evidence_complete and attack_measured
                                    and execution_strength == 1.0
                                    and effectiveness < 0.40)
        deprecate_cond = (measured_ineffectiveness and overhead > 0.60
                          and survivability < 0.40)
        low_impact_cond = (measured_ineffectiveness and effectiveness < 0.30
                           and overhead < 0.30 and survivability < 0.30)
        optimize_cond = overhead > 0.70 and survivability > 0.50 and effectiveness > 0.50
        monitor_cond = (0.40 <= effectiveness < 0.60) or (0.40 <= survivability < 0.60)

        if deprecate_cond or low_impact_cond:
            recommendation = RetirementStatus.DEPRECATE
            if deprecate_cond:
                reason = (
                    f"Low effectiveness ({effectiveness:.2f}), high overhead ({overhead:.2f}), "
                    f"low survivability ({survivability:.2f})"
                )
            else:
                reason = (
                    f"Low overall impact: effectiveness={effectiveness:.2f}, "
                    f"survivability={survivability:.2f}"
                )
        elif optimize_cond:
            recommendation = RetirementStatus.OPTIMIZE
            reason = (
                f"High overhead ({overhead:.2f}) despite decent effectiveness "
                f"({effectiveness:.2f}) and survivability ({survivability:.2f})"
            )
        elif overall >= 0.55 and effectiveness >= 0.50:
            recommendation = RetirementStatus.KEEP
            reason = f"Good protection value: effectiveness={effectiveness:.2f}, overhead={overhead:.2f}"
        elif monitor_cond:
            recommendation = RetirementStatus.MONITOR
            reason = (
                f"Borderline metrics: effectiveness={effectiveness:.2f}, "
                f"survivability={survivability:.2f}, overhead={overhead:.2f}"
            )
        elif overall >= 0.40:
            recommendation = RetirementStatus.MONITOR
            reason = f"Moderate overall score ({overall:.2f}), needs monitoring"
        elif not evidence_complete:
            # LA-529/LA-1494: absent or incomplete measured evidence is not
            # evidence of ineffectiveness.  The honest operational action is
            # to monitor and collect the missing attack/execution/cost data.
            recommendation = RetirementStatus.MONITOR
            missing = []
            if not attack_measured:
                missing.append("attack-resistance")
            if not execution_measured:
                missing.append("execution")
            if not cost_measured:
                missing.append("performance-cost")
            reason = (
                "Measured evidence incomplete (%s missing) -- integration "
                "bookkeeping cannot authorize retirement; integration "
                f"completeness={effectiveness:.2f}"
                % ("+".join(missing) if missing else "no measured input")
            )
        else:
            recommendation = RetirementStatus.MONITOR
            reason = (
                f"Low overall score ({overall:.2f}) across measured dimensions; "
                "insufficient positive evidence for deprecation"
            )

        if not recommendation_authoritative:
            reason += " [non-authoritative: evidence-capped]"
        else:
            reason += " [authoritative: measured-complete]"

        return RetirementAssessment(
            feature_name=feature_name,
            effectiveness_score=round(effectiveness, 4),
            overhead_score=round(overhead, 4),
            survivability_score=round(survivability, 4),
            overall_score=round(overall, 4),
            recommendation=recommendation,
            reason=reason,
            has_tests=has_tests,
            has_runtime=has_runtime,
            has_implementation=has_implementation,
            cli_flag_present=cli_flag_present,
            stage_present=stage_present,
            evidence_basis=evidence_basis,
            evidence_complete=evidence_complete,
            evidence_capped=evidence_capped,
            recommendation_authoritative=recommendation_authoritative,
        )

    def assess_all_features(self) -> Dict[str, RetirementAssessment]:
        """Assess every feature in the feature map."""
        results: Dict[str, RetirementAssessment] = {}
        for feature_name in self.feature_map:
            results[feature_name] = self.assess_feature(feature_name)
        return results

    def generate_report(self) -> RetirementReport:
        """Assess all features and produce a RetirementReport with counts."""
        assessments = self.assess_all_features()
        deprecate = sum(1 for a in assessments.values() if a.recommendation == RetirementStatus.DEPRECATE)
        monitor = sum(1 for a in assessments.values() if a.recommendation == RetirementStatus.MONITOR)
        keep = sum(1 for a in assessments.values() if a.recommendation == RetirementStatus.KEEP)
        optimize = sum(1 for a in assessments.values() if a.recommendation == RetirementStatus.OPTIMIZE)
        measured_complete = sum(1 for a in assessments.values() if a.evidence_basis == "measured-complete")
        measured_partial = sum(1 for a in assessments.values() if a.evidence_basis == "measured-partial")
        integration_proxy = sum(1 for a in assessments.values() if a.evidence_basis == "integration-proxy")
        authoritative = sum(1 for a in assessments.values() if a.recommendation_authoritative)
        timestamp = datetime.now(timezone.utc).isoformat()
        return RetirementReport(
            assessments=assessments,
            deprecate_count=deprecate,
            monitor_count=monitor,
            keep_count=keep,
            optimize_count=optimize,
            total_features=len(assessments),
            timestamp=timestamp,
            measured_complete_count=measured_complete,
            measured_partial_count=measured_partial,
            integration_proxy_count=integration_proxy,
            authoritative_recommendation_count=authoritative,
        )
