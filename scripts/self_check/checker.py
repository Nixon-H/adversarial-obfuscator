"""
self_check/checker.py — Self-audit orchestration across ten categories (F180)

# TWIN AUDITORS (different scopes, do not merge): scripts/independent_review/
# auditor.py (external cross-check of pipeline artifacts, F197/F200) and
# scripts/claim_verifier/verifier.py (per-claim evidence scoring, F172 —
# consumed BY this self-audit).

Purpose:
    Implements the SelfChecker class that runs audits across source, tests,
    reachability, proofs, benchmarks, claims/evidence, metrics, debt,
    assumptions, and reality. Each audit category is a separate method.

Architectural Role:
    Core orchestration layer. Reads pipeline reports from the build directory
    and runs heuristic checks to produce an VerificationReport with overall score.

Security Relevance:
    Provides a single holistic score representing the project's security
    posture health. A failing grade prevents releases with known gaps.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import sys
import time
from typing import Dict, List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.common import BUILD_DIR
from scripts.self_check import VerificationFinding, VerificationCategory, VerificationReport, score_to_grade


class SelfChecker:
    """Orchestrates a ten-category self-audit and produces an VerificationReport.

    Audit categories: source, tests, reachability, proofs, benchmarks,
    claims (evidence), metrics, debt (technical debt), assumptions, reality.
    Each returns an VerificationCategory with score and findings.
    """
    def __init__(self, build_dir: str = BUILD_DIR):
        self.build_dir = build_dir
        self.findings: List[VerificationFinding] = []
        self.source_path: Optional[str] = None

    @staticmethod
    def _sha256_file(path: str) -> str | None:
        try:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            return h.hexdigest()
        except (OSError, TypeError):
            return None

    def _reject_unattested(self, cat: VerificationCategory,
                           findings: List[VerificationFinding],
                           category: str, reason: str) -> VerificationCategory:
        """Fail closed when a JSON summary lacks checkable provenance.

        Local unsigned reports are not cryptographic proof; the audit can
        nevertheless require the detailed artifact/witness rows and internal
        consistency that the real pipeline emits.  Bare aggregate JSON is
        self-assertion, not security evidence.
        """
        findings.append(VerificationFinding(
            category=category, severity="critical",
            title=f"Unattested {category} summary",
            description=reason,
            recommendation=("Use the pipeline-generated detailed report and "
                            "retain the underlying artifacts/witness rows"),
        ))
        cat.max_score = 40
        cat.score = 0.0
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    def _benchmark_provenance_error(self, report: dict) -> str | None:
        try:
            from scripts.benchmark.ai_eval import AIBenchmark, compute_protection_score
        except Exception as exc:
            return f"benchmark scorer unavailable for independent recomputation: {exc}"
        missing = []
        for metric in AIBenchmark.METRICS:
            value = report.get(metric)
            if (not isinstance(value, dict) or "score" not in value
                    or len(value) < 2):
                missing.append(metric)
        if missing:
            return ("benchmark report lacks detailed metric evidence for: "
                    + ", ".join(missing))
        for key in ("_original_path", "_protected_path"):
            path = report.get(key)
            if not isinstance(path, str) or not os.path.isfile(path):
                return f"benchmark artifact correlation missing or unreadable: {key}"
        try:
            overall = float(report.get("overall", report.get("overall_score", 0)))
            recomputed = float(compute_protection_score(report))
        except (TypeError, ValueError):
            return "benchmark overall score is not numeric"
        if abs(overall - recomputed) > 0.02:
            return (f"benchmark overall {overall} does not match recomputed "
                    f"metric evidence {recomputed}")
        return None

    def _claims_provenance_error(self, summary: dict) -> str | None:
        ledger_path = os.path.join(self.build_dir, "evidence_ledger.json")
        if not os.path.isfile(ledger_path):
            return "evidence_ledger.json backing ledger is missing"
        try:
            with open(ledger_path, encoding="utf-8") as f:
                ledger = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            return f"evidence ledger is unreadable: {exc}"
        claims = ledger.get("claims")
        evidence = ledger.get("evidence")
        if not isinstance(claims, dict) or not claims:
            return "backing ledger contains no claim witness rows"
        if not isinstance(evidence, dict):
            return "backing ledger contains no evidence rows"
        total_evidence = 0
        verified_evidence = 0
        for claim, rows in evidence.items():
            if claim not in claims or not isinstance(rows, list):
                return "backing ledger evidence rows do not correspond to claims"
            for row in rows:
                if not isinstance(row, dict):
                    return "backing ledger contains a malformed evidence row"
                total_evidence += 1
                path = row.get("evidence_path")
                digest = row.get("evidence_hash")
                if not isinstance(path, str) or not isinstance(digest, str):
                    return "evidence row lacks artifact path/hash provenance"
                actual = self._sha256_file(path)
                if actual is None or actual != digest:
                    return f"evidence artifact hash mismatch or missing: {path}"
                if row.get("verified") is True:
                    verified_evidence += 1
        checks = (
            ("total_claims", len(claims)),
            ("total_evidence", total_evidence),
            ("verified_evidence", verified_evidence),
        )
        for key, expected in checks:
            if summary.get(key) != expected:
                return (f"evidence summary {key}={summary.get(key)!r} does not "
                        f"match backing ledger value {expected}")
        expected_coverage = round((verified_evidence / max(total_evidence, 1)) * 100, 2)
        try:
            reported_coverage = float(summary.get("coverage_pct", -1))
        except (TypeError, ValueError):
            return "evidence coverage percentage is not numeric"
        if abs(reported_coverage - expected_coverage) > 0.02:
            return "evidence coverage percentage does not match backing ledger"
        return None

    @staticmethod
    def _assumptions_provenance_error(report: dict) -> str | None:
        rows = report.get("assumptions")
        if not isinstance(rows, list) or not rows:
            return "assumption report lacks per-assumption runtime witness rows"
        required_keys = {"feature", "assumption", "assumption_type",
                         "checked_at_runtime", "satisfied", "evidence"}
        for row in rows:
            if not isinstance(row, dict) or not required_keys.issubset(row):
                return "assumption witness row lacks required provenance fields"
        counts = {
            "total_count": len(rows),
            "satisfied_count": sum(1 for r in rows if r.get("satisfied") is True),
            "unsatisfied_count": sum(1 for r in rows if r.get("satisfied") is False),
            "unknown_count": sum(1 for r in rows if r.get("satisfied") is None),
        }
        for key, expected in counts.items():
            if report.get(key) != expected:
                return (f"assumption summary {key}={report.get(key)!r} does not "
                        f"match witness rows value {expected}")
        critical_rows = [r for r in rows if r.get("required") and r.get("satisfied") is False]
        critical_summary = report.get("critical_unsatisfied", [])
        if not isinstance(critical_summary, list):
            return "critical_unsatisfied is not detailed witness rows"
        if len(critical_summary) != len(critical_rows):
            return "critical_unsatisfied summary does not match witness rows"
        return None

    @staticmethod
    def _reality_provenance_error(report: dict) -> str | None:
        features = report.get("feature_scores")
        if not isinstance(features, dict) or not features:
            return "reality report lacks per-feature analysis rows"
        required = {"implemented_score", "reachability_score",
                    "runtime_execution_score", "attack_impact_score",
                    "reality_score", "evidence_count", "missing_evidence"}
        values = []
        for name, row in features.items():
            if not isinstance(row, dict) or not required.issubset(row):
                return f"reality feature row lacks provenance fields: {name}"
            try:
                values.append(float(row["reality_score"]))
            except (TypeError, ValueError):
                return f"reality feature score is not numeric: {name}"
        try:
            overall = float(report.get("overall_reality_score"))
        except (TypeError, ValueError):
            return "overall reality score is not numeric"
        if abs(overall - (sum(values) / len(values))) > 0.05:
            return "overall reality score does not match feature analysis rows"
        expected_gaps = {name for name, row in features.items()
                         if float(row["reality_score"]) < 25.0}
        gaps = report.get("critical_gaps", [])
        if isinstance(gaps, list) and set(gaps) != expected_gaps:
            return "critical reality gaps do not match feature analysis rows"
        return None

    # ------------------------------------------------------------------ #
    # Source audit
    # ------------------------------------------------------------------ #
    def scan_source(self, payload_path: Optional[str] = None) -> VerificationCategory:
        """Audit source code quality: syntax, function count, line count, TODOs, unsafe imports."""
        cat = VerificationCategory(name="source", score=0, max_score=100)
        findings: List[VerificationFinding] = []

        if payload_path and os.path.isfile(payload_path):
            self.source_path = payload_path
            with open(payload_path) as f:
                source = f.read()
            try:
                tree = ast.parse(source)
            except SyntaxError as e:
                findings.append(VerificationFinding(
                    category="source", severity="critical",
                    title="Syntax error in source",
                    description=f"Payload source has syntax errors: {e}",
                    recommendation="Fix syntax errors before building",
                    file=payload_path,
                ))
                cat.max_score = 20
                cat.findings = findings
                cat.score = 0.0
                return cat

            fn_count = sum(1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
            line_count = len(source.splitlines())

            cat.max_score = 100
            score = 100.0

            if fn_count == 0:
                findings.append(VerificationFinding(
                    category="source", severity="major",
                    title="No functions in source",
                    description="Source contains zero function definitions",
                    recommendation="Ensure the payload defines at least one function",
                    file=payload_path,
                    metric_name="function_count", metric_value=0.0, threshold=1.0,
                ))
                score -= 30.0

            if line_count > 5000:
                findings.append(VerificationFinding(
                    category="source", severity="minor",
                    title="Large source file",
                    description=f"Source has {line_count} lines, may impact build performance",
                    recommendation="Consider splitting into modules",
                    file=payload_path,
                    metric_name="line_count", metric_value=float(line_count), threshold=5000.0,
                ))
                score -= 5.0

            todo_count = len(re.findall(r"#.*TODO|#.*FIXME|#.*HACK", source))
            if todo_count > 5:
                findings.append(VerificationFinding(
                    category="source", severity="minor",
                    title="Unresolved TODOs",
                    description=f"Found {todo_count} TODO comments in source",
                    recommendation="Address all TODOs before release",
                    file=payload_path,
                    metric_name="todo_count", metric_value=float(todo_count), threshold=5.0,
                ))
                score -= 5.0

            # LA-875: the pre-fix inspected only bare `import x` nodes --
            # `from pickle import loads`, dynamic __import__, importlib
            # usage, and direct eval/exec CALLS all escaped detection,
            # while ordinary os/subprocess imports were categorically
            # penalized without use context.  Detection is now
            # construct-aware: dangerous deserialization modules in any
            # import form, dynamic-import machinery, and eval/exec call
            # sites; os/subprocess alone no longer penalize since their
            # legitimate use dominates this codebase.
            dangerous_modules = ('pickle', 'marshal', 'shelve')
            unsafe: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        if root in dangerous_modules:
                            unsafe.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module and node.module.split(".")[0] in dangerous_modules:
                        unsafe.append(f"from {node.module}")
                elif isinstance(node, ast.Call):
                    func = node.func
                    dotted = ""
                    parts = []
                    while isinstance(func, ast.Attribute):
                        parts.append(func.attr)
                        func = func.value
                    if isinstance(func, ast.Name):
                        parts.append(func.id)
                    dotted = ".".join(reversed(parts))
                    if dotted in ("eval", "exec", "__import__"):
                        unsafe.append(f"{dotted}() call")
                    elif dotted in ("importlib.import_module", "importlib.__import__"):
                        unsafe.append(f"{dotted}() dynamic import")
                    elif dotted.endswith(".loads") and any(
                            m in dotted for m in dangerous_modules):
                        unsafe.append(f"{dotted}() deserialization")
            if unsafe:
                findings.append(VerificationFinding(
                    category="source", severity="major",
                    title="Potentially unsafe constructs",
                    description=f"Dangerous constructs in source: {', '.join(sorted(set(unsafe))[:8])}",
                    recommendation="Consider sandboxing or replacing unsafe modules",
                    file=payload_path,
                ))
                score -= 15.0

            cat.score = max(0.0, score)
        else:
            cat.max_score = 20
            findings.append(VerificationFinding(
                category="source", severity="major",
                title="No source payload available",
                description="Payload path not provided or file not found",
                recommendation="Supply a valid --payload argument",
            ))
            cat.score = 0.0

        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Tests audit
    # ------------------------------------------------------------------ #
    def _execute_test_probe(self, tests_dir: str) -> dict:
        """Execute pytest probes for genuine test validation evidence.

        LA-874: file counts never validated that tests pass.  Two honest
        probes: collection integrity across the tree (the CI failure
        pattern) and a bounded execution sample.  Both are labeled as
        what they are -- sampled execution evidence, not full-suite proof.
        """
        import subprocess
        result = {"evidence_kind": "sampled execution", "executed": False}
        # Nested-execution guard: when the self-checker runs inside a pytest
        # process (benchmark/integration tests driving auditor.run), these
        # subprocess probes multiply catastrophically -- pytest-benchmark
        # repeats the callable for calibration, so each iteration spawned
        # minutes of nested pytest, hanging the enclosing suite for hours
        # (the security-licensing partition stall). Inside pytest the
        # pin-test signal is already being measured by the enclosing run;
        # the probes exist for standalone operation.
        if os.environ.get("PYTEST_CURRENT_TEST"):
            result["skipped_nested_pytest"] = True
            return result
        try:
            coll = subprocess.run(
                [sys.executable, "-m", "pytest", "--co", "-q", tests_dir,
                 "-p", "no:cacheprovider", "--ignore=tests/legacy"],
                capture_output=True, timeout=120, cwd=_ROOT,
                env={**os.environ, "TMPDIR": os.environ.get("TMPDIR", "/tmp")},
            )
            if coll.returncode not in (0, 5):
                errout = (coll.stderr + coll.stdout).decode(errors="replace")
                result["collection_errors"] = errout[-400:]
        except (subprocess.TimeoutExpired, OSError) as exc:
            result["collection_errors"] = f"collection probe failed: {type(exc).__name__}"
        # bounded execution probe: the regression pin tests are fast and
        # deterministic -- a genuine pass/fail signal
        pin_files = sorted(
            f for f in os.listdir(tests_dir)
            if f.startswith("test_linefix_") and f.endswith(".py")
        )[:20]
        if pin_files:
            try:
                run = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "-x",
                     *[os.path.join(tests_dir, f) for f in pin_files],
                     "-p", "no:cacheprovider", "--tb=no"],
                    capture_output=True, timeout=180, cwd=_ROOT,
                )
                out = run.stdout.decode(errors="replace")
                result["executed"] = True
                import re as _re
                mpass = _re.search(r"(\d+) passed", out)
                mfail = _re.search(r"(\d+) failed", out)
                result["passed"] = int(mpass.group(1)) if mpass else 0
                result["failed"] = int(mfail.group(1)) if mfail else 0
                result["probe_files"] = len(pin_files)
            except subprocess.TimeoutExpired:
                result["probe_timeout"] = True
            except OSError:
                pass
        return result

    def scan_tests(self) -> VerificationCategory:
        """Audit test coverage: test file count, benchmark file count, test function count."""
        cat = VerificationCategory(name="tests", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        tests_dir = os.path.join(_ROOT, "tests")
        score = 100.0

        if not os.path.isdir(tests_dir):
            findings.append(VerificationFinding(
                category="tests", severity="critical",
                title="Tests directory missing",
                description=f"No tests/ directory found at {tests_dir}",
                recommendation="Create a tests/ directory with unit tests",
            ))
            cat.max_score = 20
            cat.score = 0.0
            cat.findings = findings
            return cat

        test_files = [f for f in os.listdir(tests_dir) if f.startswith("test_") and f.endswith(".py")]
        bench_files = [f for f in os.listdir(tests_dir) if f.startswith("bench_") and f.endswith(".py")]

        if len(test_files) == 0:
            findings.append(VerificationFinding(
                category="tests", severity="critical",
                title="No test files",
                description="No test_*.py files found in tests/",
                recommendation="Add unit test files",
                metric_name="test_file_count", metric_value=0.0, threshold=1.0,
            ))
            score -= 50.0
        elif len(test_files) < 5:
            findings.append(VerificationFinding(
                category="tests", severity="major",
                title="Low test file count",
                description=f"Only {len(test_files)} test files found, expected at least 5",
                recommendation="Add more test coverage",
                metric_name="test_file_count", metric_value=float(len(test_files)), threshold=5.0,
            ))
            score -= 20.0

        if len(bench_files) == 0:
            findings.append(VerificationFinding(
                category="tests", severity="major",
                title="No benchmark files",
                description="No bench_*.py files found in tests/",
                recommendation="Add benchmark files to track performance",
                metric_name="bench_file_count", metric_value=0.0, threshold=1.0,
            ))
            score -= 15.0

        total_tests = 0
        for tf in test_files:
            tfp = os.path.join(tests_dir, tf)
            try:
                with open(tfp) as f:
                    content = f.read()
                # LA-876: the pre-fix counted the TEXT "def test_" --
                # comments, strings, dead code, and nested helpers all
                # inflated the count.  Counting is now AST-verified:
                # only real top-level test functions/methods count.
                tree = ast.parse(content)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if node.name.startswith("test_"):
                            total_tests += 1
            except Exception:
                pass

        # LA-874: static counts are structural evidence only.  Genuine
        # test validation requires EXECUTION -- collection integrity for
        # the whole tree plus a bounded execution probe.
        execution = self._execute_test_probe(tests_dir)
        cat.execution_evidence = execution

        if total_tests == 0:
            findings.append(VerificationFinding(
                category="tests", severity="critical",
                title="No test functions",
                description="Zero test functions across all test files",
                recommendation="Implement test functions using pytest",
                metric_name="test_function_count", metric_value=0.0, threshold=1.0,
            ))
            score -= 30.0
        elif total_tests < 20:
            findings.append(VerificationFinding(
                category="tests", severity="major",
                title="Low test function count",
                description=f"Only {total_tests} test functions found, expected at least 20",
                recommendation="Increase test coverage",
                metric_name="test_function_count", metric_value=float(total_tests), threshold=20.0,
            ))
            score -= 10.0

        # LA-874: execution outcomes dominate the score -- static file
        # counts cannot validate that tests pass.
        if execution.get("collection_errors"):
            findings.append(VerificationFinding(
                category="tests", severity="critical",
                title="Test collection errors",
                description=f"pytest collection failed: {execution['collection_errors'][:200]}",
                recommendation="Fix collection integrity -- one bad import aborts the suite",
                metric_name="collection_integrity", metric_value=0.0, threshold=1.0,
            ))
            score -= 60.0
        if execution.get("executed"):
            failed = execution.get("failed", 0)
            passed = execution.get("passed", 0)
            if failed > 0:
                findings.append(VerificationFinding(
                    category="tests", severity="critical",
                    title=f"{failed} executed tests FAILING",
                    description=f"execution probe: {passed} passed, {failed} failed",
                    recommendation="Fix failing tests -- passing is the evidence, not file count",
                    metric_name="test_failures", metric_value=float(failed), threshold=0.0,
                ))
                score -= min(50.0, failed * 10.0)
        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Reachability audit
    # ------------------------------------------------------------------ #
    def check_reachability(self, reachability_report: Optional[dict] = None) -> VerificationCategory:
        """Audit feature reachability: loads reachability_report.json and checks unreachable/partial feature ratios."""
        cat = VerificationCategory(name="reachability", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0

        if reachability_report is None:
            rp = os.path.join(self.build_dir, "reachability_report.json")
            if os.path.isfile(rp):
                try:
                    # LA-880: read the atomically-produced artifact once and
                    # validate the parsed document itself.  The old two-read
                    # hash sample proved nothing about concurrent modification
                    # and still consumed the inconsistent parse.  Production
                    # writes this report with atomic_write(), so one open sees
                    # one complete generation; foreign partial/mixed writes are
                    # rejected by schema/count consistency below.
                    with open(rp, "rb") as f:
                        raw = f.read()
                    reachability_report = json.loads(raw)
                except (json.JSONDecodeError, OSError) as exc:
                    findings.append(VerificationFinding(
                        category="reachability", severity="critical",
                        title="Unreadable reachability report",
                        description="Report could not be read as one JSON document: %s" % exc,
                        recommendation="Regenerate reachability_report.json through the pipeline",
                        file=rp,
                    ))
                    reachability_report = None

        consistency_error = None
        if isinstance(reachability_report, dict):
            features_probe = reachability_report.get("features")
            for key in ("total_features", "reachable_count",
                        "partially_reachable_count", "unreachable_count"):
                value = reachability_report.get(key)
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    consistency_error = "count field %s is missing, negative, or non-integer" % key
                    break
            if consistency_error is None and not isinstance(features_probe, dict):
                consistency_error = "features field is missing or not an object"
            if consistency_error is None:
                total = reachability_report["total_features"]
                if total != len(features_probe):
                    consistency_error = "total_features does not equal the feature row count"
                status_counts = {"reachable": 0, "partially_reachable": 0, "unreachable": 0}
                for name, row in features_probe.items():
                    if not isinstance(row, dict) or row.get("status") not in status_counts:
                        consistency_error = "feature row %r is malformed or has unknown status" % name
                        break
                    status_counts[row["status"]] += 1
                if consistency_error is None and (
                        status_counts["reachable"] != reachability_report["reachable_count"]
                        or status_counts["partially_reachable"] != reachability_report["partially_reachable_count"]
                        or status_counts["unreachable"] != reachability_report["unreachable_count"]):
                    consistency_error = "status counts contradict the feature rows"
        elif reachability_report is not None:
            consistency_error = "report root is not an object"
        if consistency_error:
            findings.append(VerificationFinding(
                category="reachability", severity="critical",
                title="Internally inconsistent reachability report",
                description=consistency_error + "; refusing to audit mixed/partial content",
                recommendation="Regenerate the report atomically; do not edit it in place",
                file=locals().get("rp") if reachability_report is not None else None,
            ))
            cat.max_score = 30
            cat.score = 0.0
            cat.findings = findings
            self.findings.extend(findings)
            return cat

        if not reachability_report:
            findings.append(VerificationFinding(
                category="reachability", severity="major",
                title="No reachability report",
                description="Reachability report not available, build with --reachability-report",
                recommendation="Run the pipeline with --reachability-report flag",
            ))
            cat.max_score = 50
            cat.score = 0.0
            cat.findings = findings
            return cat

        # LA-873: parse the schema the analyzer ACTUALLY emits --
        # integer counts plus a features dict with per-feature status.
        # The pre-fix read list keys that never existed, so len([])
        # reported zero unreachable features on every audit.
        total = reachability_report.get("total_features", 0) or 1
        features = reachability_report.get("features", {}) or {}
        if features:
            unreachable = [
                name for name, entry in features.items()
                if isinstance(entry, dict) and entry.get("status") == "unreachable"
            ]
            partial = [
                name for name, entry in features.items()
                if isinstance(entry, dict) and entry.get("status") == "partially_reachable"
            ]
        else:
            # count fields are the authoritative fallback
            unreachable_count = reachability_report.get("unreachable_count", 0) or 0
            partial_count = reachability_report.get("partially_reachable_count", 0) or 0
            unreachable = [f"feature-{i}" for i in range(unreachable_count)]
            partial = [f"feature-{i}" for i in range(partial_count)]

        unreachable_pct = len(unreachable) / total * 100
        partial_pct = len(partial) / total * 100

        cat.max_score = 100

        if unreachable_pct > 10:
            findings.append(VerificationFinding(
                category="reachability", severity="critical",
                title=f"High unreachable feature ratio: {unreachable_pct:.1f}%",
                description=f"{len(unreachable)} of {total} features are unreachable",
                recommendation="Ensure all features have CLI flags wired in build.py",
                metric_name="unreachable_pct", metric_value=unreachable_pct, threshold=10.0,
            ))
            score -= 40.0
        elif unreachable_pct > 0:
            findings.append(VerificationFinding(
                category="reachability", severity="major",
                title=f"Some unreachable features: {unreachable_pct:.1f}%",
                description=f"{len(unreachable)} of {total} features are unreachable",
                recommendation="Wire missing features into build.py",
                metric_name="unreachable_pct", metric_value=unreachable_pct, threshold=0.0,
            ))
            score -= 20.0

        if partial_pct > 30:
            findings.append(VerificationFinding(
                category="reachability", severity="major",
                title=f"High partially-reachable feature ratio: {partial_pct:.1f}%",
                description=f"{len(partial)} of {total} features are only partially reachable",
                recommendation="Ensure complete wiring for partially reachable features",
                metric_name="partial_pct", metric_value=partial_pct, threshold=30.0,
            ))
            score -= 15.0

        if features:
            reachable = [
                name for name, entry in features.items()
                if isinstance(entry, dict) and entry.get("status") == "reachable"
            ]
        else:
            reachable = [f"feature-{i}" for i in range(
                reachability_report.get("reachable_count", 0) or 0)]
        if len(reachable) < total / 2:
            findings.append(VerificationFinding(
                category="reachability", severity="critical",
                title="Less than half of features are fully reachable",
                description=f"Only {len(reachable)}/{total} features are fully reachable",
                recommendation="Audit wiring for all features",
                metric_name="reachable_count", metric_value=float(len(reachable)), threshold=total / 2,
            ))
            score -= 30.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Proofs audit
    # ------------------------------------------------------------------ #
    def check_proofs(self) -> VerificationCategory:
        """Audit proof certificates: count total/failed proofs, check for missing proof categories."""
        cat = VerificationCategory(name="proofs", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0
        proofs_dir = os.path.join(self.build_dir, "proofs")

        if not os.path.isdir(proofs_dir):
            findings.append(VerificationFinding(
                category="proofs", severity="major",
                title="No proofs directory",
                description=f"No proofs/ directory in build artifacts at {proofs_dir}",
                recommendation="Run pipeline with --prove-vm, --prove-fragments, --verify-mutations, etc.",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        proof_categories: Dict[str, int] = {}
        total_proofs = 0
        failed_proofs = 0

        corrupted_proofs = 0
        unrecognized_schema = 0
        for root, dirs, files in os.walk(proofs_dir):
            for fn in files:
                if fn.endswith(".json"):
                    fp = os.path.join(root, fn)
                    try:
                        with open(fp) as f:
                            data = json.load(f)
                    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
                        # LA-877: the pre-fix silently ignored parse
                        # failures -- corrupted evidence vanished.  It
                        # now counts as corrupted evidence, honestly
                        # visible and scored against the audit.
                        corrupted_proofs += 1
                        continue
                    total_proofs += 1
                    # LA-877: the pre-fix fell through unrelated keys
                    # (validated/equivalent/passed) defaulting false --
                    # a proof using none of those keys read as failed.
                    # Missing validation keys are now UNRECOGNIZED
                    # schema evidence, not failure evidence.
                    if isinstance(data, dict):
                        if "validated" in data:
                            validated = bool(data["validated"])
                        elif "equivalent" in data:
                            validated = bool(data["equivalent"])
                        elif "passed" in data:
                            validated = bool(data["passed"])
                        else:
                            validated = None
                            unrecognized_schema += 1
                        if validated is False:
                            failed_proofs += 1
                    pcat = os.path.basename(root)
                    proof_categories[pcat] = proof_categories.get(pcat, 0) + 1

        if corrupted_proofs:
            findings.append(VerificationFinding(
                category="proofs", severity="major",
                title="Corrupted proof evidence",
                description=f"{corrupted_proofs} proof file(s) unreadable -- corrupted evidence, not absence",
                recommendation="Investigate corrupted proof artifacts before trusting the audit",
                metric_name="corrupted_proofs", metric_value=float(corrupted_proofs), threshold=0.0,
            ))
            score -= 25.0
        if unrecognized_schema:
            findings.append(VerificationFinding(
                category="proofs", severity="minor",
                title="Unrecognized proof schemas",
                description=f"{unrecognized_schema} proof file(s) carry no validated/equivalent/passed key -- unverifiable, not failed",
                recommendation="Standardize proof certificate schema keys",
                metric_name="unrecognized_proof_schema", metric_value=float(unrecognized_schema), threshold=0.0,
            ))

        if total_proofs == 0:
            findings.append(VerificationFinding(
                category="proofs", severity="major",
                title="No proof certificates found",
                description="Zero proof JSON files in proofs/ directory",
                recommendation="Run pipeline with proof-related flags",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        cat.max_score = 100

        if failed_proofs > 0:
            fail_pct = failed_proofs / total_proofs * 100
            findings.append(VerificationFinding(
                category="proofs", severity="critical" if fail_pct > 10 else "major",
                title=f"{failed_proofs}/{total_proofs} proofs failed ({fail_pct:.1f}%)",
                description=f"Failed proofs across categories: {', '.join(proof_categories.keys())}",
                recommendation="Investigate and fix failing proofs",
                metric_name="failed_proof_pct", metric_value=fail_pct, threshold=10.0,
            ))
            score -= min(fail_pct * 2, 50.0)

        missing_cats = {"vm", "fragment", "watermark", "mutation", "jit", "proof_carrying"} - set(proof_categories.keys())
        if missing_cats:
            findings.append(VerificationFinding(
                category="proofs", severity="minor",
                title=f"Missing proof categories: {', '.join(sorted(missing_cats))}",
                description=f"Proofs not generated for: {', '.join(sorted(missing_cats))}",
                recommendation="Enable proof generation for missing categories",
            ))
            score -= 10.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Benchmarks audit
    # ------------------------------------------------------------------ #
    def scan_benchmarks(self) -> VerificationCategory:
        """Audit benchmark results: check overall score and sub-scores against thresholds."""
        cat = VerificationCategory(name="benchmarks", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0

        benchmark_report = None
        brp = os.path.join(self.build_dir, "benchmark_report.json")
        if os.path.isfile(brp):
            try:
                with open(brp) as f:
                    benchmark_report = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        if not benchmark_report:
            findings.append(VerificationFinding(
                category="benchmarks", severity="major",
                title="No benchmark report",
                description="benchmark_report.json not found in build artifacts",
                recommendation="Run pipeline with --benchmark flag",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        provenance_error = self._benchmark_provenance_error(benchmark_report)
        if provenance_error is not None:
            return self._reject_unattested(
                cat, findings, "benchmarks", provenance_error)

        cat.max_score = 100
        overall = benchmark_report.get("overall", benchmark_report.get("overall_score", 0))
        if isinstance(overall, str):
            try:
                overall = float(overall)
            except (ValueError, TypeError):
                overall = 0.0
        else:
            overall = float(overall) if overall else 0.0

        if overall < 1.0:
            findings.append(VerificationFinding(
                category="benchmarks", severity="major",
                title="Low benchmark overall score",
                description=f"Overall benchmark score is {overall:.2f}",
                recommendation="Improve obfuscation effectiveness",
                metric_name="benchmark_overall", metric_value=overall, threshold=1.0,
            ))
            score -= 20.0

        sub_scores = benchmark_report.get("subscores", benchmark_report.get("metrics", {}))
        if isinstance(sub_scores, dict):
            for k, v in sub_scores.items():
                if isinstance(v, dict):
                    vs = v.get("score", v.get("value", 0))
                else:
                    vs = v
                try:
                    vs = float(vs)
                except (ValueError, TypeError):
                    continue
                if vs < 0.3:
                    findings.append(VerificationFinding(
                        category="benchmarks", severity="minor",
                        title=f"Low benchmark sub-score: {k}",
                        description=f"Sub-score '{k}' is {vs:.2f}, below 0.3 threshold",
                        recommendation=f"Investigate and improve {k}",
                        metric_name=f"bench_{k}", metric_value=vs, threshold=0.3,
                    ))
                    score -= 5.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Claims / Evidence audit
    # ------------------------------------------------------------------ #
    def check_claims(self) -> VerificationCategory:
        """Audit evidence/claims from evidence_report.json: unverified claims, evidence coverage, total claims."""
        cat = VerificationCategory(name="claims", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0

        evidence_report = None
        erp = os.path.join(self.build_dir, "evidence_report.json")
        if os.path.isfile(erp):
            try:
                with open(erp) as f:
                    evidence_report = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        if not evidence_report:
            findings.append(VerificationFinding(
                category="claims", severity="major",
                title="No evidence report",
                description="evidence_report.json not found — run with --evidence-ledger",
                recommendation="Run pipeline with --evidence-ledger to build evidence",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        provenance_error = self._claims_provenance_error(evidence_report)
        if provenance_error is not None:
            return self._reject_unattested(
                cat, findings, "claims", provenance_error)

        cat.max_score = 100

        total_claims = evidence_report.get("total_claims", 0)
        total_evidence = evidence_report.get("total_evidence", 0)
        coverage_pct = evidence_report.get("coverage_pct", evidence_report.get("evidence_coverage", 0))
        unverified = evidence_report.get("unverified_claims", evidence_report.get("claims_without_evidence", []))

        if isinstance(unverified, list) and len(unverified) > 0:
            findings.append(VerificationFinding(
                category="claims", severity="major",
                title=f"{len(unverified)} unverified claims",
                description=f"Claims without supporting evidence: {', '.join(unverified[:5])}",
                recommendation="Add evidence (source, tests, benchmarks) for all claims",
                metric_name="unverified_claims", metric_value=float(len(unverified)), threshold=0.0,
            ))
            score -= 20.0

        if total_claims == 0:
            findings.append(VerificationFinding(
                category="claims", severity="critical",
                title="No claims registered",
                description="Evidence ledger contains zero claims",
                recommendation="Register protection claims in the evidence ledger",
                metric_name="total_claims", metric_value=0.0, threshold=1.0,
            ))
            score -= 30.0

        if total_evidence == 0 and total_claims > 0:
            findings.append(VerificationFinding(
                category="claims", severity="critical",
                title="Claims with no evidence",
                description=f"{total_claims} claims exist but zero evidence entries",
                recommendation="Attach source files, tests, and runtime traces to claims",
                metric_name="total_evidence", metric_value=0.0, threshold=1.0,
            ))
            score -= 30.0

        if isinstance(coverage_pct, (int, float)) and coverage_pct < 50:
            findings.append(VerificationFinding(
                category="claims", severity="major",
                title=f"Low evidence coverage: {coverage_pct:.1f}%",
                description=f"Only {coverage_pct:.1f}% of evidence is verified",
                recommendation="Increase evidence verification coverage",
                metric_name="coverage_pct", metric_value=float(coverage_pct), threshold=50.0,
            ))
            score -= 15.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Metrics audit
    # ------------------------------------------------------------------ #
    def check_metrics(self) -> VerificationCategory:
        """Audit resilience metrics from metrics_report.json: check overall resilience score."""
        cat = VerificationCategory(name="metrics", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0

        metrics_report = None
        mrp = os.path.join(self.build_dir, "metrics_report.json")
        if os.path.isfile(mrp):
            try:
                with open(mrp) as f:
                    metrics_report = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        if not metrics_report:
            findings.append(VerificationFinding(
                category="metrics", severity="major",
                title="No metrics report",
                description="metrics_report.json not found — run with --metrics",
                recommendation="Run pipeline with --metrics flag",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        cat.max_score = 100
        overall = metrics_report.get("overall", metrics_report.get("overall_score", 0))
        try:
            overall = float(overall) if overall else 0.0
        except (ValueError, TypeError):
            overall = 0.0

        if overall < 0.5:
            findings.append(VerificationFinding(
                category="metrics", severity="critical",
                title=f"Low resilience metrics: {overall:.3f}",
                description=f"Overall resilience score is {overall:.3f}, below 0.5 threshold",
                recommendation="Increase obfuscation intensity or use --min-resilience",
                metric_name="resilience_overall", metric_value=overall, threshold=0.5,
            ))
            score -= 40.0
        elif overall < 0.8:
            findings.append(VerificationFinding(
                category="metrics", severity="major",
                title=f"Below-target resilience: {overall:.3f}",
                description=f"Overall resilience score is {overall:.3f}, below 0.8 target",
                recommendation="Consider tuning obfuscation parameters",
                metric_name="resilience_overall", metric_value=overall, threshold=0.8,
            ))
            score -= 20.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Debt audit (technical debt indicators)
    # ------------------------------------------------------------------ #
    def check_debt(self) -> VerificationCategory:
        """Audit technical debt: count stub functions, pass statements, NotImplementedErrors, TODO markers in all scripts."""
        cat = VerificationCategory(name="debt", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0
        scripts_dir = os.path.join(_ROOT, "scripts")

        stub_count = 0
        pass_count = 0
        todo_count = 0
        notimpl_count = 0
        total_files = 0

        for root, dirs, files in os.walk(scripts_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in files:
                if fn.endswith(".py"):
                    total_files += 1
                    fp = os.path.join(root, fn)
                    try:
                        with open(fp, encoding="utf-8", errors="ignore") as f:
                            content = f.read()
                        if "def " in content:
                            tree = ast.parse(content)
                            for node in ast.walk(tree):
                                if isinstance(node, ast.FunctionDef):
                                    if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                                        stub_count += 1
                                    if len(node.body) == 1 and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) and node.body[0].value.value and "TODO" in str(node.body[0].value.value):
                                        todo_count += 1
                    except (SyntaxError, Exception):
                        pass

            for fn in files:
                if fn.endswith(".py"):
                    fp = os.path.join(root, fn)
                    try:
                        with open(fp, encoding="utf-8", errors="ignore") as f:
                            content = f.read()
                        if "pass" in content:
                            pc = len(re.findall(r"^\s+pass\s*$", content, re.MULTILINE))
                            pass_count += pc
                        if "NotImplementedError" in content:
                            notimpl_count += content.count("NotImplementedError")
                        if "TODO" in content or "FIXME" in content:
                            todo_count += len(re.findall(r"(TODO|FIXME|HACK|XXX)", content))
                    except Exception:
                        pass

        cat.max_score = 100

        if stub_count > 5:
            findings.append(VerificationFinding(
                category="debt", severity="major",
                title=f"{stub_count} stub functions detected",
                description=f"Found {stub_count} functions with only 'pass' body",
                recommendation="Implement stub functions or mark as explicit stubs",
                metric_name="stub_functions", metric_value=float(stub_count), threshold=5.0,
            ))
            score -= min(stub_count * 5.0, 30.0)

        if pass_count > 50:
            findings.append(VerificationFinding(
                category="debt", severity="minor",
                title=f"High pass statement count: {pass_count}",
                description=f"Found {pass_count} 'pass' statements across scripts",
                recommendation="Review and replace unnecessary pass statements",
                metric_name="pass_statements", metric_value=float(pass_count), threshold=50.0,
            ))
            score -= 5.0

        if notimpl_count > 3:
            findings.append(VerificationFinding(
                category="debt", severity="major",
                title=f"{notimpl_count} NotImplementedError references",
                description=f"Found {notimpl_count} references to NotImplementedError",
                recommendation="Implement the missing functionality",
                metric_name="not_implemented", metric_value=float(notimpl_count), threshold=3.0,
            ))
            score -= 15.0

        if todo_count > 10:
            findings.append(VerificationFinding(
                category="debt", severity="minor",
                title=f"High TODO/FIXME count: {todo_count}",
                description=f"Found {todo_count} TODO/FIXME/HACK/XXX markers",
                recommendation="Resolve all unfinished work markers",
                metric_name="todo_markers", metric_value=float(todo_count), threshold=10.0,
            ))
            score -= 5.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Assumptions audit
    # ------------------------------------------------------------------ #
    def check_assumptions(self) -> VerificationCategory:
        """Audit runtime assumptions from assumption_report.json: critical unsatisfied, unknown, and total."""
        cat = VerificationCategory(name="assumptions", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0

        assumption_report = None
        arp = os.path.join(self.build_dir, "assumption_report.json")
        if os.path.isfile(arp):
            try:
                with open(arp) as f:
                    assumption_report = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        if not assumption_report:
            findings.append(VerificationFinding(
                category="assumptions", severity="major",
                title="No assumption report",
                description="assumption_report.json not found — run with --assumptions-report",
                recommendation="Run pipeline with --assumptions-report flag",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        provenance_error = self._assumptions_provenance_error(assumption_report)
        if provenance_error is not None:
            return self._reject_unattested(
                cat, findings, "assumptions", provenance_error)

        cat.max_score = 100

        unsatisfied = assumption_report.get("unsatisfied_count", assumption_report.get("unsatisfied", 0))
        critical = assumption_report.get("critical_unsatisfied", [])
        if isinstance(critical, int):
            critical_unsatisfied = critical
        elif isinstance(critical, list):
            critical_unsatisfied = len(critical)
        else:
            critical_unsatisfied = 0
        unknown = assumption_report.get("unknown_count", assumption_report.get("unknown", 0))

        if critical_unsatisfied > 0:
            findings.append(VerificationFinding(
                category="assumptions", severity="critical",
                title=f"{critical_unsatisfied} critical unsatisfied assumptions",
                description="Critical assumptions that are not met in the runtime environment",
                recommendation="Fix critical assumptions or document the gaps",
                metric_name="critical_unsatisfied", metric_value=float(critical_unsatisfied), threshold=0.0,
            ))
            score -= 40.0

        if unsatisfied > critical_unsatisfied:
            minor_unsat = unsatisfied - critical_unsatisfied
            findings.append(VerificationFinding(
                category="assumptions", severity="major",
                title=f"{minor_unsat} non-critical unsatisfied assumptions",
                description=f"Assumptions not met: {minor_unsat}",
                recommendation="Review and address unsatisfied assumptions",
                metric_name="unsatisfied_assumptions", metric_value=float(unsatisfied), threshold=0.0,
            ))
            score -= 15.0

        if unknown > 0:
            findings.append(VerificationFinding(
                category="assumptions", severity="minor",
                title=f"{unknown} assumptions in unknown state",
                description=f"Assumptions that could not be verified: {unknown}",
                recommendation="Add runtime capability checks for unknown assumptions",
                metric_name="unknown_assumptions", metric_value=float(unknown), threshold=0.0,
            ))
            score -= 5.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Reality audit
    # ------------------------------------------------------------------ #
    def check_reality(self) -> VerificationCategory:
        """Audit reality scores from reality_report.json: overall score, critical gaps."""
        cat = VerificationCategory(name="reality", score=0, max_score=100)
        findings: List[VerificationFinding] = []
        score = 100.0

        reality_report = None
        rrp = os.path.join(self.build_dir, "reality_report.json")
        if os.path.isfile(rrp):
            try:
                with open(rrp) as f:
                    reality_report = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        if not reality_report:
            findings.append(VerificationFinding(
                category="reality", severity="major",
                title="No reality score report",
                description="reality_report.json not found — run with --reality-score",
                recommendation="Run pipeline with --reality-score flag",
            ))
            cat.max_score = 40
            cat.score = 0.0
            cat.findings = findings
            return cat

        provenance_error = self._reality_provenance_error(reality_report)
        if provenance_error is not None:
            return self._reject_unattested(
                cat, findings, "reality", provenance_error)

        cat.max_score = 100

        overall_reality = reality_report.get("overall_reality_score", reality_report.get("score", 0))
        try:
            overall_reality = float(overall_reality)
        except (ValueError, TypeError):
            overall_reality = 0.0

        if overall_reality < 50:
            findings.append(VerificationFinding(
                category="reality", severity="critical",
                title=f"Low reality score: {overall_reality:.1f}/100",
                description="Reality score measures how grounded each feature is in actual implementation",
                recommendation="Improve reality scores by adding implementations, tests, and evidence",
                metric_name="reality_score", metric_value=overall_reality, threshold=50.0,
            ))
            score -= 40.0
        elif overall_reality < 75:
            findings.append(VerificationFinding(
                category="reality", severity="major",
                title=f"Below-target reality score: {overall_reality:.1f}/100",
                description="Target is 75+ for a credible security posture",
                recommendation="Strengthen implementation and evidence for weak features",
                metric_name="reality_score", metric_value=overall_reality, threshold=75.0,
            ))
            score -= 20.0

        critical_gaps = reality_report.get("critical_gaps", [])
        if isinstance(critical_gaps, list) and len(critical_gaps) > 0:
            findings.append(VerificationFinding(
                category="reality", severity="critical",
                title=f"{len(critical_gaps)} critical reality gaps",
                description=f"Features with reality score < 25: {', '.join(critical_gaps[:5])}",
                recommendation="Focus on features with critical reality gaps",
                metric_name="critical_gaps", metric_value=float(len(critical_gaps)), threshold=0.0,
            ))
            score -= 30.0

        cat.score = max(0.0, score)
        cat.findings = findings
        self.findings.extend(findings)
        return cat

    # ------------------------------------------------------------------ #
    # Run full audit
    # ------------------------------------------------------------------ #
    def run(self, payload_path: Optional[str] = None) -> VerificationReport:
        """Run all ten audit categories and produce a composite VerificationReport with overall score and grade."""
        # LA-879: the pre-fix never reset self.findings -- calling run()
        # twice on one SelfChecker duplicated findings and inflated
        # severity counts.  Each run now starts from a clean slate.
        self.findings = []
        categories: Dict[str, VerificationCategory] = {}
        categories["source"] = self.scan_source(payload_path)
        categories["tests"] = self.scan_tests()
        categories["reachability"] = self.check_reachability()
        categories["proofs"] = self.check_proofs()
        categories["benchmarks"] = self.scan_benchmarks()
        categories["claims"] = self.check_claims()
        categories["metrics"] = self.check_metrics()
        categories["debt"] = self.check_debt()
        categories["assumptions"] = self.check_assumptions()
        categories["reality"] = self.check_reality()

        total_score = sum(c.score for c in categories.values())
        total_max = sum(c.max_score for c in categories.values())
        overall_score = (total_score / total_max * 100) if total_max else 0.0

        critical = sum(1 for f in self.findings if f.severity == "critical")
        major = sum(1 for f in self.findings if f.severity == "major")
        minor = sum(1 for f in self.findings if f.severity == "minor")

        report = VerificationReport(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            overall_score=round(overall_score, 1),
            overall_grade=score_to_grade(overall_score),
            categories=categories,
            total_findings=len(self.findings),
            critical_findings=critical,
            major_findings=major,
            minor_findings=minor,
        )
        # LA-874: measurement-basis honesty.  Most categories count files,
        # functions, TODO strings, JSON keys, proof files, or report
        # presence -- structural hygiene evidence.  They do not validate
        # exploit resistance, artifact identity/freshness, or end-to-end
        # security truth.  The tests category now carries sampled
        # execution evidence, but even that is a bounded probe, not
        # full-suite proof.  Consumers must not read the composite grade
        # as release security validation.
        report.measurement_basis = (
            "structural_hygiene_plus_sampled_execution_not_security_validation"
        )
        return report
