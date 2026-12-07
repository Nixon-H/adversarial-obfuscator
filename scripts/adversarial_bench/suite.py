"""
adversarial_bench/suite.py — adversarial test execution and reporting (F175)

Purpose:
    Execute AdversarialTest cases through the real subsystem harness in
    adversarial_bench.targets, record outcome/vulnerability status, and produce
    an auditable report.  There is no bare-exec fallback and no generic
    source-code callback at the evidence boundary: the default runner invokes
    the actual proof verifier, watermark embedder/extractor, coverage analyzer,
    synthesis engine, and leakage scorer selected by each case's target_system.

Architectural Role:
    Execution layer.  Consumes AdversarialTest cases from the generator and
    produces an AdversarialSuite with results.  A target runner may be injected
    at construction time for controlled unit tests; reports from injected
    runners are explicitly marked non-authoritative.

Security Relevance:
    Reported vulnerabilities must be measurements against real target systems,
    not artifacts of executing test text in a bare Python interpreter.
"""

from __future__ import annotations

import ast
import datetime
import time
from datetime import timezone
from typing import Any, Dict, List, Optional

from .generator import AdversarialBenchGenerator, AdversarialTest, AdversarialSuite
from .targets import AdversarialTargetRunner, RealAdversarialTargetRunner, TargetExecution


class AdversarialTestSuite:
    """Manage adversarial test execution, recording, and reporting.

    The production evidence path is RealAdversarialTargetRunner.  Constructor
    injection exists only so classification logic can be tested with controlled
    target doubles; reports honestly expose that they are not authoritative
    target evidence in that mode.
    """

    def __init__(self, target_runner: Optional[AdversarialTargetRunner] = None):
        self.tests: List[AdversarialTest] = []
        self.results: List[Dict[str, Any]] = []
        self._start_time: float = 0.0
        self._elapsed_ms: float = 0.0
        self.target_runner = target_runner or RealAdversarialTargetRunner()
        self.target_runner_name = type(self.target_runner).__name__
        self.evidence_authoritative = type(self.target_runner) is RealAdversarialTargetRunner
        self.evidence_model = (
            "real-target-execution-v1" if self.evidence_authoritative
            else "injected-target-runner-test-double"
        )

    def load_tests(self, generator: AdversarialBenchGenerator, count: int = 20) -> None:
        """Load tests from a generator into this suite."""
        self.tests = generator.generate_all(count=count)

    def _invalid_input_execution(self, test: AdversarialTest, exc: BaseException) -> TargetExecution:
        return TargetExecution(
            outcome="invalid-input",
            actual_result="invalid-input:%s" % type(exc).__name__,
            vulnerability_detected=False,
            error=str(exc),
            evidence={
                "entrypoint": "input-validation",
                "target_not_reached": True,
                "reason": "malformed adversarial test source is harness invalidity, not target evidence",
            },
        )

    def _coerce_execution(self, value: Any) -> TargetExecution:
        """Normalize a runner result.

        Test doubles may return a bare value for a successful measurement.
        Production runners return TargetExecution.  Bare values are treated as
        non-vulnerable processing results; only explicit TargetExecution or a
        resource exception can carry vulnerability evidence.
        """
        if isinstance(value, TargetExecution):
            return value
        return TargetExecution(
            outcome="processed",
            actual_result=str(value),
            vulnerability_detected=False,
            evidence={"entrypoint": self.target_runner_name},
        )

    def run_test(self, test: AdversarialTest) -> Dict[str, Any]:
        """Execute one adversarial test against its real target and record results."""
        start = time.perf_counter()
        error = None

        try:
            ast.parse(test.source_code, filename="<%s>" % test.test_id, mode="exec")
        except (SyntaxError, ValueError) as exc:
            # LA-1499: malformed attack input is harness invalidity, never a
            # proof/watermark/coverage/synthesis/leakage vulnerability.
            execution = self._invalid_input_execution(test, exc)
        else:
            try:
                execution = self._coerce_execution(self.target_runner.execute(test))
            except (TimeoutError, MemoryError, RecursionError) as exc:
                # Resource exhaustion in the target is the vulnerability class
                # these attacks probe for.
                execution = TargetExecution(
                    outcome="vulnerable",
                    actual_result="resource-exhaustion:%s" % type(exc).__name__,
                    vulnerability_detected=True,
                    error=str(exc),
                    evidence={
                        "entrypoint": self.target_runner_name,
                        "resource_failure": type(exc).__name__,
                    },
                )
            except Exception as exc:
                # LA-307: ordinary rejection/failure is robustness information,
                # not a vulnerability.  Counting it as one inverted the metric.
                execution = TargetExecution(
                    outcome="rejected",
                    actual_result="rejected:%s" % type(exc).__name__,
                    vulnerability_detected=False,
                    error=str(exc),
                    evidence={
                        "entrypoint": self.target_runner_name,
                        "runner_exception": type(exc).__name__,
                    },
                )

        error = execution.error
        test.actual_result = execution.actual_result
        elapsed = time.perf_counter() - start

        record = {
            "test_id": test.test_id,
            "target_system": test.target_system,
            "attack_type": test.attack_type,
            "expected_failure": test.expected_failure,
            "actual_result": str(test.actual_result),
            "outcome": execution.outcome,
            "error": error,
            "vulnerability_detected": bool(execution.vulnerability_detected),
            "elapsed_ms": round(elapsed * 1000, 2),
            "severity": test.severity,
            "target_runner": self.target_runner_name,
            "evidence_model": self.evidence_model,
            "target_evidence": execution.evidence,
        }
        return record

    def run_all(self) -> AdversarialSuite:
        """Run all loaded tests through the configured target harness."""
        self._start_time = time.perf_counter()
        self.results = []

        for test in self.tests:
            record = self.run_test(test)
            self.results.append(record)
        self._elapsed_ms = (time.perf_counter() - self._start_time) * 1000

        vulnerabilities = [r for r in self.results if r["vulnerability_detected"]]
        failing_targets = sorted(set(r["target_system"] for r in vulnerabilities))

        suite = AdversarialSuite(
            tests=self.tests,
            total=len(self.tests),
            vulnerabilities_found=len(vulnerabilities),
            failing_targets=failing_targets,
            timestamp=datetime.datetime.now(timezone.utc).isoformat(),
            evidence_model=self.evidence_model,
            evidence_authoritative=self.evidence_authoritative,
            target_runner=self.target_runner_name,
        )
        return suite

    def generate_report(self) -> Dict[str, Any]:
        """Generate a structured report dict from the current results."""
        if not self.results:
            return {"error": "No results to report. Run run_all() first."}

        vulnerabilities = [r for r in self.results if r["vulnerability_detected"]]
        by_system: Dict[str, List[Dict]] = {}
        outcomes: Dict[str, int] = {}
        for r in self.results:
            by_system.setdefault(r["target_system"], []).append(r)
            outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1

        report = {
            "timestamp": datetime.datetime.now(timezone.utc).isoformat(),
            "total_tests": len(self.results),
            "vulnerabilities_found": len(vulnerabilities),
            "vulnerability_rate": round(len(vulnerabilities) / max(len(self.results), 1) * 100, 2),
            "failing_targets": sorted(set(r["target_system"] for r in vulnerabilities)),
            "total_elapsed_ms": round(self._elapsed_ms, 2),
            "evidence_model": self.evidence_model,
            "evidence_authoritative": self.evidence_authoritative,
            "target_runner": self.target_runner_name,
            "outcomes": outcomes,
            "by_system": {},
        }

        for system, records in by_system.items():
            sys_vulns = [r for r in records if r["vulnerability_detected"]]
            report["by_system"][system] = {
                "total": len(records),
                "vulnerabilities": len(sys_vulns),
                "average_elapsed_ms": round(sum(r["elapsed_ms"] for r in records) / max(len(records), 1), 2),
                "tests": records,
            }

        return report

    def get_vulnerabilities(self) -> List[Dict[str, Any]]:
        """Return only the results where a vulnerability was detected."""
        if not self.results:
            return []
        return [r for r in self.results if r["vulnerability_detected"]]
