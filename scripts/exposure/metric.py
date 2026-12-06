"""
metric.py

Purpose:
Computes the plaintext exposure metric from an event stream. The
exposure score represents the percentage of execution time during
which sensitive data is exposed in plaintext memory.

Architectural Role:
Core metric computation for the exposure module. Reads events from
ExposureTracker, computes component-level and function-level scores,
and generates an ExposureReport with remediation recommendations.

Execution Context:
Instantiated with an ExposureTracker that has been populated by
instrumentors during pipeline execution. The generate_report() method
is called at build completion to produce the final exposure assessment.

Dependencies:
- tracker (ExposureEventType, ExposureTracker)
- Standard library (math, dataclasses, typing)

Security Relevance:
The exposure score directly quantifies one of the most critical attack
surfaces: memory disclosure. A score of 0 means data is never in
plaintext; 100 means data is always in plaintext. Security regression
gates use this score to enforce exposure budgets.

Maintenance Notes:
- The score formula (time_ratio * 0.5 + contiguity_ratio * 0.3 +
  appearance_frequency * 0.2) is heuristic; adjust weights based on
  empirical correlation with real-world attacks.
- The max_contiguous_exposure calculation assumes that PLAINTEXT_APPEARS
  and PLAINTEXT_DISAPPEARS events are properly matched. Unmatched
  events will cause incorrect contiguity measurements.
"""

from __future__ import annotations
import math  # noqa: F401 (this line binds a name used by an embedded template)
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .tracker import ExposureEventType, ExposureTracker


@dataclass
class ExposureReport:
    """
    Complete plaintext exposure analysis report.

    Contains the overall exposure score (0-100), per-component and
    per-function breakdowns, total exposure/execution times, event
    count, and human-readable remediation recommendations.
    """

    overall_score: float
    component_scores: Dict[str, float]
    function_scores: Dict[str, float]
    total_exposure_ns: int
    total_execution_ns: int
    event_count: int
    recommendations: List[str] = field(default_factory=list)
    # LA-1561: evidence composition -- how many events are genuine
    # runtime measurements vs build-time structural facts.  A report
    # whose numerics rest on zero measured events is honest only if the
    # consumer can SEE that; the count alone used to hide it.
    measured_event_count: int = 0
    structural_event_count: int = 0

    def to_dict(self) -> dict:
        """Serialize the report to a JSON-compatible dict."""
        return {
            "overall_score": self.overall_score,
            "component_scores": self.component_scores,
            "function_scores": self.function_scores,
            "total_exposure_ns": self.total_exposure_ns,
            "total_execution_ns": self.total_execution_ns,
            "event_count": self.event_count,
            "measured_event_count": self.measured_event_count,
            "structural_event_count": self.structural_event_count,
            "recommendations": self.recommendations,
        }


class PlaintextExposureMetric:
    """
    Computes the plaintext exposure score from an exposure event stream.

    The score factors in three dimensions:
    - Time ratio: how much of total execution time data is in plaintext
    - Contiguity: how long the longest continuous exposure window is
    - Frequency: how many separate exposure events occur
    """

    def __init__(self, tracker: ExposureTracker) -> None:
        """
        Initialize the metric with a reference to an ExposureTracker.
        The tracker must already contain the events to analyze.
        """
        self._tracker = tracker

    def compute_exposure_score(self, total_execution_ns: Optional[int] = None) -> float:
        """
        Compute the overall exposure score (0-100).

        Higher values indicate more exposure (worse security). The
        score combines time ratio (50% weight), contiguity ratio
        (30% weight), and appearance frequency (20% weight).
        """
        events = self._tracker.get_events()
        if not events:
            return 0.0  # No plaintext ever exposed -> zero exposure

        # LA-1561: measurement arithmetic uses ONLY runtime-measured
        # events.  Build-time structural facts (recorded back-to-back at
        # instrumentation time) carry no runtime timing; letting them
        # count appearances, span the execution window, or open
        # contiguity windows fabricates precise-looking but meaningless
        # plaintext lifetimes.
        measured = [ev for ev in events if ev.provenance == "runtime_measured"]

        if total_execution_ns is None:
            if measured:
                total_execution_ns = measured[-1].timestamp_ns - measured[0].timestamp_ns
            else:
                total_execution_ns = 1
        if total_execution_ns <= 0:
            total_execution_ns = 1

        # LA-519: total exposure must be the UNION of exposure windows
        # across all keys -- per-key sums double-count overlapping
        # parallel exposures and could exceed total execution time.
        merged_exposure = self._compute_merged_exposure_ns(measured)
        # LA-517: the defaulted denominator is the instrumentation span
        # itself, so the ratio is instrumentation-relative, never
        # program-relative.  It is a valid upper bound on what the
        # instrumentation observed but says nothing about uninstrumented
        # runtime; consumers needing program-relative evidence must pass
        # a real execution duration.  Ratios are clamped to [0,1]: with
        # merged windows the union can never exceed the window it is
        # measured against.
        time_ratio = min(1.0, merged_exposure / total_execution_ns)
        appearances = sum(
            1 for ev in measured if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS
        )
        max_contiguous = self._compute_max_contiguous_exposure()
        max_possible = total_execution_ns
        contiguity_ratio = min(1.0, max_contiguous / max_possible) if max_possible > 0 else 0.0

        raw_score = (time_ratio * 0.5 + contiguity_ratio * 0.3 + min(appearances / 100.0, 1.0) * 0.2) * 100.0
        return max(0.0, min(100.0, raw_score))

    def _compute_merged_exposure_ns(self, measured) -> int:
        """Union of all exposure windows across keys, depth-aware.

        LA-519: pairing per key with a nesting depth counter, then
        merging the resulting intervals globally, so overlapping windows
        -- within one key or across parallel components -- count once.
        """
        per_key = {}
        for ev in measured:
            if ev.event_type in (ExposureEventType.PLAINTEXT_APPEARS,
                                 ExposureEventType.PLAINTEXT_DISAPPEARS):
                per_key.setdefault((ev.component, ev.function), []).append(ev)
        intervals = []
        for key_events in per_key.values():
            depth = 0
            start = None
            for ev in sorted(key_events, key=lambda e: e.timestamp_ns):
                if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS:
                    if depth == 0:
                        start = ev.timestamp_ns
                    depth += 1
                else:
                    if depth > 0:
                        depth -= 1
                        if depth == 0 and start is not None:
                            intervals.append((start, ev.timestamp_ns))
                            start = None
            if depth > 0 and start is not None:
                end = max((e.timestamp_ns for e in measured), default=start)
                intervals.append((start, max(end, start)))
        if not intervals:
            return 0
        intervals.sort()
        total = 0
        cur_start, cur_end = intervals[0]
        for s, e in intervals[1:]:
            if s <= cur_end:
                cur_end = max(cur_end, e)
            else:
                total += cur_end - cur_start
                cur_start, cur_end = s, e
        total += cur_end - cur_start
        return total

    def _compute_max_contiguous_exposure(self) -> int:
        """Find the longest continuous plaintext exposure window in nanoseconds.

        Windows are matched per (component, function) pair — the same keying
        ExposureTracker.get_exposure_duration uses.  They were previously
        matched by data_hash, but instrumentors record the appearance with
        the plaintext bytes and the disappearance with the encrypted bytes,
        so the hashes never agreed and EVERY window reported zero contiguity.
        """
        events = self._tracker.get_events()
        active_starts: Dict[tuple, int] = {}
        max_duration = 0
        for ev in events:
            if ev.provenance != "runtime_measured":
                # LA-1561: structural events never open lifetime windows.
                continue
            key = (ev.component, ev.function)
            if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS:
                if key not in active_starts:
                    active_starts[key] = ev.timestamp_ns
            elif ev.event_type == ExposureEventType.PLAINTEXT_DISAPPEARS:
                start = active_starts.pop(key, None)
                if start is not None:
                    duration = ev.timestamp_ns - start
                    if duration > max_duration:
                        max_duration = duration
        return max_duration

    def compute_component_scores(self) -> Dict[str, float]:
        """Compute per-component exposure scores (e.g., 'microjit', 'fragmentation')."""
        events = self._tracker.get_events()
        if not events:
            return {}

        # LA-1561: appearance frequency is a measurement -- structural
        # build-time facts are not plaintext appearances.
        measured = [ev for ev in events if ev.provenance == "runtime_measured"]
        components = {ev.component for ev in measured}
        scores: Dict[str, float] = {}
        for comp in components:
            comp_events = [ev for ev in measured if ev.component == comp]
            if not comp_events:
                scores[comp] = 0.0
                continue
            comp_time_range = comp_events[-1].timestamp_ns - comp_events[0].timestamp_ns
            if comp_time_range <= 0:
                comp_time_range = 1
            # LA-518: scores were appearance-count / arbitrary-constant,
            # discarding the measured time ranges -- a nanosecond and a
            # minute of exposure scored identically.  The honest axis is
            # measured exposure DURATION as a share of the component's
            # observed span: a component whose plaintext is exposed for
            # the whole span scores maximal; brief exposure scores low.
            # Appearance frequency remains as a minor axis because many
            # short exposures are operationally worse than one short one.
            comp_keys = {(ev.component, ev.function) for ev in comp_events}
            exposure_ns = sum(
                self._tracker.get_exposure_duration(comp, fn) for _, fn in comp_keys)
            duration_share = min(1.0, exposure_ns / comp_time_range)
            appears = sum(
                1 for ev in comp_events
                if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS
            )
            freq_axis = min(appears / 100.0, 1.0)
            raw = (duration_share * 0.8 + freq_axis * 0.2) * 100.0
            scores[comp] = max(0.0, min(100.0, raw))
        return scores

    def compute_function_scores(self) -> Dict[str, float]:
        """Compute per-function exposure scores across all components."""
        events = self._tracker.get_events()
        if not events:
            return {}

        measured = [ev for ev in events if ev.provenance == "runtime_measured"]
        functions = {(ev.component, ev.function) for ev in measured}
        scores: Dict[str, float] = {}
        for comp, func in functions:
            fn_events = [ev for ev in measured if ev.component == comp and ev.function == func]
            if not fn_events:
                scores[f"{comp}:{func}"] = 0.0
                continue
            fn_time_range = fn_events[-1].timestamp_ns - fn_events[0].timestamp_ns
            if fn_time_range <= 0:
                fn_time_range = 1
            appears = sum(
                1 for ev in fn_events
                if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS
            )
            raw = (min(appears / 10.0, 1.0)) * 100.0
            scores[f"{comp}:{func}"] = max(0.0, min(100.0, raw))
        return scores

    def generate_report(self, total_execution_ns: Optional[int] = None) -> ExposureReport:
        """
        Generate a complete ExposureReport with scores and recommendations.

        Recommendations are generated from the scores: high component
        scores suggest component-level issues, high function scores
        suggest specific function-level problems.
        """
        events = self._tracker.get_events()
        total_exposure = self._tracker.get_total_exposure_time()
        if total_execution_ns is None:
            if events:
                total_execution_ns = events[-1].timestamp_ns - events[0].timestamp_ns
            else:
                total_execution_ns = 1
        if total_execution_ns <= 0:
            total_execution_ns = 1

        overall = self.compute_exposure_score(total_execution_ns)
        component_scores = self.compute_component_scores()
        function_scores = self.compute_function_scores()

        recommendations: List[str] = []
        # LA-516: unmatched plaintext appearances are the worst-case
        # outcome -- surface them explicitly, since they now count
        # toward exposure instead of vanishing from the measurement.
        unmatched = self._tracker.get_unmatched_appearances() if hasattr(self._tracker, "get_unmatched_appearances") else []
        for comp, fn, _ts in unmatched:
            recommendations.append(
                f"CRITICAL: plaintext in '{comp}/{fn}' never disappeared -- "
                "worst-case memory exposure (never wiped or re-encrypted).")
        if overall > 50:
            recommendations.append("Plaintext exposure score is high (>50). Consider encrypting data earlier.")
        if total_exposure > total_execution_ns // 2:
            recommendations.append("Data is in plaintext for more than half the execution time.")
        for comp, score in component_scores.items():
            if score > 60:
                recommendations.append(f"Component '{comp}' has high exposure ({score:.1f}). Review encryption boundaries.")
        for fn_key, score in function_scores.items():
            if score > 70:
                recommendations.append(f"Function '{fn_key}' has critical exposure ({score:.1f}). Consider re-encrypting immediately after use.")

        # LA-1561: a report with zero measured evidence must SAY so in
        # the recommendations -- the numerics describe no runtime
        # observation, and treating them as measurement is fabrication.
        n_measured = sum(1 for ev in events if ev.provenance == "runtime_measured")
        n_structural = len(events) - n_measured
        if events and n_measured == 0:
            recommendations.insert(0,
                "NO RUNTIME EVIDENCE: every event is build-time structural "
                "provenance -- scores reflect zero measured runtime "
                "exposure observation, not a measured lifetime.")

        return ExposureReport(
            overall_score=round(overall, 2),
            component_scores=component_scores,
            function_scores=function_scores,
            total_exposure_ns=total_exposure,
            total_execution_ns=total_execution_ns,
            event_count=len(events),
            recommendations=recommendations,
            measured_event_count=n_measured,
            structural_event_count=n_structural,
        )

    def to_dict(self) -> dict:
        return self.generate_report().to_dict()


def compute_exposure_score(tracker: ExposureTracker) -> float:
    metric = PlaintextExposureMetric(tracker)
    return metric.compute_exposure_score()
