"""
test_self_check.py

Tests for Self-Audit Agent (Feature 180).

Test coverage:
- Positive tests verify source audit, test audit, reachability, proofs, benchmarks,
  claims, metrics, debt, assumptions, reality, and full run
- Negative tests verify missing files, syntax errors, empty directories
"""
import hashlib
import json
import os
import sys
import tempfile


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.self_check import VerificationFinding, VerificationCategory, VerificationReport, score_to_grade
from scripts.self_check.checker import SelfChecker


def _write_attested_benchmark_report(tmpdir):
    """Write a benchmark report with the detailed metric/artifact evidence
    the real AIBenchmark emits."""
    original = os.path.join(tmpdir, "original.py")
    protected = os.path.join(tmpdir, "protected.py")
    with open(original, "w") as f:
        f.write("def f():\n    return 1\n")
    with open(protected, "w") as f:
        f.write("def x():\n    return 1\n")
    metrics = {
        key: {"score": 0.8, "measurement": f"{key} witness"}
        for key in (
            "naming_recovery", "semantic_leakage", "static_confusion",
            "decompilation_resistance", "complexity_impact", "entropy",
        )
    }
    report = dict(metrics)
    report.update({
        "overall": 0.8,
        "subscores": {"naming": {"score": 0.8}},
        "_original_path": original,
        "_protected_path": protected,
    })
    with open(os.path.join(tmpdir, "benchmark_report.json"), "w") as f:
        json.dump(report, f)


def _write_attested_evidence_reports(tmpdir):
    """Write an evidence summary plus hash-correlated backing ledger."""
    artifact = os.path.join(tmpdir, "stage_result.json")
    with open(artifact, "w") as f:
        json.dump({"ran": True}, f)
    digest = hashlib.sha256(open(artifact, "rb").read()).hexdigest()
    claim = "ROP chain integrity"
    ledger = {
        "claims": {
            claim: {
                "claim": claim,
                "feature": "rop",
                "claim_type": "security",
                "confidence": "estimated",
                "evidence_basis": "file_existence",
                "execution_passed": None,
            }
        },
        "evidence": {
            claim: [{
                "claim": claim,
                "evidence_type": "build_artifact",
                "evidence_path": artifact,
                "evidence_hash": digest,
                "verified": True,
                "verified_at": "2026-01-01T00:00:00+00:00",
            }]
        },
        "unverified_claims": [],
        "claims_without_runtime": [claim],
    }
    summary = {
        "total_claims": 1,
        "total_evidence": 1,
        "verified_evidence": 1,
        "coverage_pct": 100.0,
        "unverified_claims": [],
    }
    with open(os.path.join(tmpdir, "evidence_ledger.json"), "w") as f:
        json.dump(ledger, f)
    with open(os.path.join(tmpdir, "evidence_report.json"), "w") as f:
        json.dump(summary, f)


def _assumption_witness_rows(count, satisfied=True):
    return [{
        "feature": f"feature-{i}",
        "assumption": f"capability-{i}",
        "assumption_type": "runtime",
        "required": True,
        "checked_at_runtime": True,
        "satisfied": satisfied,
        "evidence": "probe-witness",
    } for i in range(count)]


def _write_attested_reality_report(tmpdir):
    row = {
        "implemented_score": 85.0,
        "reachability_score": 85.0,
        "runtime_execution_score": 85.0,
        "attack_impact_score": 85.0,
        "reality_score": 85.0,
        "evidence_count": 4,
        "missing_evidence": [],
    }
    report = {
        "overall_reality_score": 85.0,
        "grade": "B",
        "critical_gaps": [],
        "feature_scores": {"ROP Compilation": dict(row)},
    }
    with open(os.path.join(tmpdir, "reality_report.json"), "w") as f:
        json.dump(report, f)


# =========================================================================
# Domain model tests (positive + negative)
# =========================================================================

class TestVerificationFinding:
    """
    Tests for VerificationFinding dataclass defaults and full construction.
    """
    def test_default_construction(self):
        af = VerificationFinding(category="test", severity="critical",
                          title="Test", description="Desc", recommendation="Rec")
        assert af.category == "test"
        assert af.severity == "critical"
        assert af.file is None
        assert af.line is None

    def test_full_construction(self):
        af = VerificationFinding(category="source", severity="major",
                          title="Unsafe import", description="os imported",
                          recommendation="Sandbox it",
                          file="/tmp/test.py", line=42,
                          metric_name="unsafe_imports", metric_value=1.0, threshold=0.0)
        assert af.metric_name == "unsafe_imports"
        assert af.metric_value == 1.0


class TestVerificationCategory:
    """
    Tests for VerificationCategory: pass/fail threshold, percentage, findings list.
    """
    def test_passed_when_above_70(self):
        cat = VerificationCategory(name="tests", score=80, max_score=100)
        assert cat.passed is True
        assert cat.percentage == 80.0

    def test_failed_when_below_70(self):
        cat = VerificationCategory(name="tests", score=30, max_score=100)
        assert cat.passed is False
        assert cat.percentage == 30.0

    def test_percentage_zero_on_zero_max(self):
        cat = VerificationCategory(name="empty", score=0, max_score=0)
        assert cat.percentage == 0.0
        assert cat.passed is False

    def test_findings_list_empty_by_default(self):
        cat = VerificationCategory(name="empty", score=100, max_score=100)
        assert cat.findings == []


class TestVerificationReport:
    """
    Tests for VerificationReport defaults and dict serialization.
    """
    def test_default_values(self):
        report = VerificationReport(timestamp="now", overall_score=0.0, overall_grade="F")
        assert report.total_findings == 0
        assert report.critical_findings == 0
        assert report.major_findings == 0
        assert report.minor_findings == 0
        assert report.categories == {}

    def test_to_dict_structure(self):
        cat = VerificationCategory(name="source", score=80, max_score=100,
                            findings=[VerificationFinding("source", "major", "X", "Y", "Z")])
        report = VerificationReport(
            timestamp="2025-01-01T00:00:00Z",
            overall_score=85.0,
            overall_grade="B",
            categories={"source": cat},
            total_findings=1, critical_findings=0, major_findings=1, minor_findings=0,
        )
        d = report.to_dict()
        assert d["overall_score"] == 85.0
        assert d["overall_grade"] == "B"
        assert d["total_findings"] == 1
        assert "source" in d["categories"]
        assert d["categories"]["source"]["passed"] is True
        assert len(d["categories"]["source"]["findings"]) == 1


class TestScoreToGrade:
    """
    Tests for A/B/C/D/F grade boundaries.
    """
    def test_a_grade(self):
        assert score_to_grade(95) == "A"
        assert score_to_grade(100) == "A"
        assert score_to_grade(90) == "A"

    def test_b_grade(self):
        assert score_to_grade(89) == "B"
        assert score_to_grade(80) == "B"
        assert score_to_grade(85) == "B"

    def test_c_grade(self):
        assert score_to_grade(79) == "C"
        assert score_to_grade(70) == "C"
        assert score_to_grade(75) == "C"

    def test_d_grade(self):
        assert score_to_grade(69) == "D"
        assert score_to_grade(50) == "D"
        assert score_to_grade(55) == "D"

    def test_f_grade(self):
        assert score_to_grade(49) == "F"
        assert score_to_grade(0) == "F"
        assert score_to_grade(25) == "F"


# =========================================================================
# SelfChecker tests
# =========================================================================

class TestSelfCheckerSource:
    """
    Tests for SelfChecker source auditing: valid, missing, syntax error, empty, unsafe imports.
    """
    def test_check_source_valid(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("def foo():\n    return 42\n")
            path = f.name
        try:
            auditor = SelfChecker()
            cat = auditor.scan_source(path)
            assert cat.name == "source"
            assert cat.score > 0
            assert cat.max_score == 100
        finally:
            os.unlink(path)

    def test_check_source_missing_file(self):
        auditor = SelfChecker()
        cat = auditor.scan_source("/nonexistent/path.py")
        assert cat.score == 0.0
        assert len(cat.findings) > 0

    def test_check_source_syntax_error(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("def broken(\n")
            path = f.name
        try:
            auditor = SelfChecker()
            cat = auditor.scan_source(path)
            assert cat.score == 0.0
        finally:
            os.unlink(path)

    def test_check_source_empty_no_functions(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("x = 1\n")
            path = f.name
        try:
            auditor = SelfChecker()
            cat = auditor.scan_source(path)
            assert cat.score <= 70
            assert any("No functions" in f.title for f in cat.findings)
        finally:
            os.unlink(path)

    def test_check_source_unsafe_imports(self):
        # LA-875 reconciliation: the pre-fix categorically penalized
        # ordinary os/subprocess imports with no use context -- the
        # audit finding itself classifies that as a defect.  Detection
        # now targets genuinely dangerous constructs: dangerous
        # deserialization modules (any import form), eval/exec calls,
        # and dynamic-import machinery.
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("from pickle import loads\ndef run():\n    return 1\n")
            path = f.name
        try:
            auditor = SelfChecker()
            cat = auditor.scan_source(path)
            assert any("unsafe" in f.title.lower() for f in cat.findings)
        finally:
            os.unlink(path)

    def test_check_source_plain_os_not_flagged(self):
        # LA-875: ordinary os/subprocess use without dangerous
        # constructs must NOT be flagged as unsafe.
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("import os\ndef run():\n    return os.getcwd()\n")
            path = f.name
        try:
            auditor = SelfChecker()
            cat = auditor.scan_source(path)
            assert not any("unsafe" in f.title.lower() for f in cat.findings)
        finally:
            os.unlink(path)

    def test_check_source_large_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("def x():\n    pass\n" * 3000)
            path = f.name
        try:
            auditor = SelfChecker()
            cat = auditor.scan_source(path)
            assert any("large" in f.title.lower() for f in cat.findings)
        finally:
            os.unlink(path)


class TestSelfCheckerTests:
    """
    TestSelfCheckerTests
    
    Positive test cases for selfauditors.
    """
    @staticmethod
    def _isolate_tests_root(monkeypatch, tmp_path):
        """Point the auditor at a small synthetic repository test tree.

        These tests exercise the probe's STANDALONE behavior, so they drop
        the pytest-run marker: the production guard correctly skips nested
        probes inside a real pytest run, and what remains to validate here
        is exactly the standalone path."""
        import importlib
        checker_mod = importlib.import_module("scripts.self_check.checker")
        monkeypatch.setattr(checker_mod, "_ROOT", str(tmp_path))
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        tests_dir = tmp_path / "tests"
        tests_dir.mkdir(exist_ok=True)
        return tests_dir

    def test_check_tests_no_tests_dir(self, monkeypatch, tmp_path):
        import importlib
        checker_mod = importlib.import_module("scripts.self_check.checker")
        monkeypatch.setattr(checker_mod, "_ROOT", str(tmp_path))
        auditor = SelfChecker()
        cat = auditor.scan_tests()
        assert cat.name == "tests"
        assert cat.score == 0.0
        assert cat.max_score == 20
        assert any(
            f.severity == "critical" and f.title == "Tests directory missing"
            for f in cat.findings
        )

    def test_check_tests_counts_files_functions_and_benchmarks(
            self, monkeypatch, tmp_path):
        tests_dir = self._isolate_tests_root(monkeypatch, tmp_path)
        one_file = (
            "def test_a():\n    pass\n"
            "def test_b():\n    pass\n"
            "def test_c():\n    pass\n"
        )
        for index in range(4):
            (tests_dir / f"test_unit_{index}.py").write_text(one_file)

        auditor = SelfChecker()
        monkeypatch.setattr(
            auditor, "_execute_test_probe",
            lambda _tests_dir: {
                "evidence_kind": "sampled execution",
                "executed": True,
                "passed": 12,
                "failed": 0,
            })
        cat = auditor.scan_tests()
        metrics = {f.metric_name: f.metric_value for f in cat.findings}
        assert metrics["test_file_count"] == 4.0
        assert metrics["bench_file_count"] == 0.0
        assert metrics["test_function_count"] == 12.0
        # 100 - 20 (fewer than 5 files) - 15 (no benchmarks)
        # - 10 (fewer than 20 test functions)
        assert cat.score == 55.0

    def test_check_tests_detects_failing_execution_probe(self, monkeypatch, tmp_path):
        tests_dir = self._isolate_tests_root(monkeypatch, tmp_path)
        (tests_dir / "test_linefix_failure.py").write_text(
            "def test_failure():\n    assert False\n")

        cat = SelfChecker().scan_tests()
        evidence = cat.execution_evidence
        assert evidence["executed"] is True
        assert evidence["failed"] >= 1
        assert any(
            f.metric_name == "test_failures" and f.metric_value >= 1
            for f in cat.findings
        )

    def test_check_tests_passing_probe_is_positive_control(self, monkeypatch, tmp_path):
        tests_dir = self._isolate_tests_root(monkeypatch, tmp_path)
        (tests_dir / "test_linefix_passing.py").write_text(
            "def test_passing():\n    assert True\n")

        cat = SelfChecker().scan_tests()
        evidence = cat.execution_evidence
        assert evidence["executed"] is True
        assert evidence["failed"] == 0
        assert evidence["passed"] >= 1
        assert not any(f.metric_name == "test_failures" for f in cat.findings)

    def test_check_tests_malformed_file_is_collection_failure(self, monkeypatch, tmp_path):
        tests_dir = self._isolate_tests_root(monkeypatch, tmp_path)
        (tests_dir / "test_linefix_broken.py").write_text(
            "def test_broken(:\n    pass\n")

        cat = SelfChecker().scan_tests()
        assert "collection_errors" in cat.execution_evidence
        assert "SyntaxError" in cat.execution_evidence["collection_errors"]
        assert any(
            f.metric_name == "collection_integrity" and f.metric_value == 0.0
            for f in cat.findings
        )


class TestSelfCheckerReachability:
    """
    TestSelfCheckerReachability
    
    Positive test cases for selfauditorreachability.
    """
    def test_check_reachability_no_report(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.check_reachability()
        assert cat.score == 0.0

    def test_check_reachability_with_report(self):
        auditor = SelfChecker()
        # LA-873/LA-880 schema: integer count fields must agree with the
        # per-feature status rows.  The pre-fix list keys belonged to the
        # schema the analyzer never emitted and are now correctly rejected
        # as an internally inconsistent report.
        report = {
            "total_features": 100,
            "reachable_count": 80,
            "partially_reachable_count": 10,
            "unreachable_count": 10,
            "features": {
                f"feature-{i}": {
                    "status": (
                        "reachable" if i < 80
                        else "partially_reachable" if i < 90
                        else "unreachable"
                    )
                }
                for i in range(100)
            },
        }
        cat = auditor.check_reachability(report)
        assert cat.score > 0
        assert cat.score <= 100

    def test_check_reachability_critical(self):
        auditor = SelfChecker()
        # LA-873 schema: the analyzer emits integer counts plus a features
        # dict keyed by name with per-feature status. The pre-LA-873 list
        # keys this test used to feed are not read at all -- a report shaped
        # like that audits as zero-unreachable regardless of content.
        report = {
            "total_features": 10,
            "reachable_count": 0,
            "partially_reachable_count": 0,
            "unreachable_count": 10,
            "features": {
                f"feature-{i}": {"status": "unreachable"}
                for i in range(10)
            },
        }
        cat = auditor.check_reachability(report)
        assert any(f.severity == "critical" for f in cat.findings)
        assert cat.score < 50


class TestSelfCheckerProofs:
    """
    TestSelfCheckerProofs
    
    Positive test cases for selfauditorproofs.
    """
    def test_check_proofs_no_dir(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.check_proofs()
        assert cat.score == 0.0

    def test_check_proofs_with_certs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            proofs_dir = os.path.join(tmpdir, "proofs", "vm")
            os.makedirs(proofs_dir)
            with open(os.path.join(proofs_dir, "vm_proof_add.json"), "w") as f:
                json.dump({"validated": True, "equivalent": True}, f)
            with open(os.path.join(proofs_dir, "vm_proof_sub.json"), "w") as f:
                json.dump({"validated": False, "equivalent": False}, f)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_proofs()
            assert cat.score > 0
            assert len(cat.findings) > 0


class TestSelfCheckerBenchmarks:
    """
    TestSelfCheckerBenchmarks
    
    Positive test cases for selfauditorbenchmarks.
    """
    def test_check_benchmarks_no_report(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.scan_benchmarks()
        assert cat.score == 0.0

    def test_check_benchmarks_with_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            _write_attested_benchmark_report(tmpdir)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.scan_benchmarks()
            assert cat.score > 50


class TestSelfCheckerClaims:
    """
    TestSelfCheckerClaims
    
    Positive test cases for selfauditorclaims.
    """
    def test_check_claims_no_report(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.check_claims()
        assert cat.score == 0.0

    def test_check_claims_with_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            _write_attested_evidence_reports(tmpdir)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_claims()
            assert cat.score > 70


class TestSelfCheckerMetrics:
    """
    TestSelfCheckerMetrics
    
    Positive test cases for selfauditormetrics.
    """
    def test_check_metrics_no_report(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.check_metrics()
        assert cat.score == 0.0

    def test_check_metrics_good_scores(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "metrics_report.json"), "w") as f:
                json.dump({"overall": 0.85}, f)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_metrics()
            assert cat.score > 70

    def test_check_metrics_low_scores(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "metrics_report.json"), "w") as f:
                json.dump({"overall": 0.3}, f)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_metrics()
            assert any(f.severity == "critical" for f in cat.findings)


class TestSelfCheckerDebt:
    """
    TestSelfCheckerDebt
    
    Positive test cases for selfauditordebt.
    """
    def test_check_debt_no_stubs(self):
        auditor = SelfChecker()
        cat = auditor.check_debt()
        assert cat.max_score == 100
        assert cat.score >= 0

    def test_check_debt_penalizes_stubs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            scripts_dir = os.path.join(tmpdir, "scripts")
            os.makedirs(scripts_dir)
            for i in range(10):
                with open(os.path.join(scripts_dir, f"stub_{i}.py"), "w") as f:
                    f.write(f"def stub_{i}():\n    pass\n")
            import scripts.self_check.checker as aud_mod
            old_root_val = getattr(aud_mod, "_ROOT", None)
            try:
                aud_mod._ROOT = tmpdir
                auditor = SelfChecker()
                cat = auditor.check_debt()
                assert any("stub" in f.title.lower() for f in cat.findings)
            finally:
                aud_mod._ROOT = old_root_val if old_root_val else os.path.dirname(
                    os.path.dirname(os.path.abspath(__file__))
                )


class TestSelfCheckerAssumptions:
    """
    TestSelfCheckerAssumptions
    
    Positive test cases for selfauditorassumptions.
    """
    def test_check_assumptions_no_report(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.check_assumptions()
        assert cat.score == 0.0

    def test_check_assumptions_clean(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            rows = _assumption_witness_rows(20, satisfied=True)
            with open(os.path.join(tmpdir, "assumption_report.json"), "w") as f:
                json.dump({
                    "total_count": 20,
                    "satisfied_count": 20,
                    "unsatisfied_count": 0,
                    "unknown_count": 0,
                    "critical_unsatisfied": [],
                    "assumptions": rows,
                }, f)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_assumptions()
            assert cat.score >= 90

    def test_check_assumptions_critical(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            rows = []
            for i in range(20):
                satisfied = True if i < 10 else (False if i < 15 else None)
                rows.append({
                    "feature": f"feature-{i}",
                    "assumption": f"capability-{i}",
                    "assumption_type": "runtime",
                    "required": True,
                    "checked_at_runtime": satisfied is not None,
                    "satisfied": satisfied,
                    "evidence": "probe-witness" if satisfied is not None else None,
                })
            critical_rows = [r for r in rows if r["satisfied"] is False]
            with open(os.path.join(tmpdir, "assumption_report.json"), "w") as f:
                json.dump({
                    "total_count": 20,
                    "satisfied_count": 10,
                    "unsatisfied_count": 5,
                    "unknown_count": 5,
                    "critical_unsatisfied": critical_rows,
                    "assumptions": rows,
                }, f)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_assumptions()
            assert any(f.severity == "critical" and "unsatisfied" in f.title
                       for f in cat.findings)
            assert cat.score < 60


class TestSelfCheckerReality:
    """
    TestSelfCheckerReality
    
    Positive test cases for selfauditorreality.
    """
    def test_check_reality_no_report(self):
        auditor = SelfChecker(build_dir="/tmp/nonexistent_build_xyz")
        cat = auditor.check_reality()
        assert cat.score == 0.0

    def test_check_reality_good(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            _write_attested_reality_report(tmpdir)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_reality()
            assert cat.score > 70

    def test_check_reality_poor(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            def row(score):
                return {
                    "implemented_score": score,
                    "reachability_score": score,
                    "runtime_execution_score": score,
                    "attack_impact_score": score,
                    "reality_score": score,
                    "evidence_count": 1,
                    "missing_evidence": ["runtime_trace"],
                }
            with open(os.path.join(tmpdir, "reality_report.json"), "w") as f:
                json.dump({
                    "overall_reality_score": 30.0,
                    "grade": "F",
                    "critical_gaps": ["CFG Flattening", "MBA Substitution"],
                    "feature_scores": {
                        "CFG Flattening": row(20.0),
                        "MBA Substitution": row(20.0),
                        "ROP Compilation": row(50.0),
                    },
                }, f)
            auditor = SelfChecker(build_dir=tmpdir)
            cat = auditor.check_reality()
            assert any(f.severity == "critical" and "reality" in f.title.lower()
                       for f in cat.findings)
            assert cat.score < 60


class TestSelfCheckerFullRun:
    """
    Tests for SelfChecker full run with and without source path.
    """
    def test_full_run_returns_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            auditor = SelfChecker(build_dir=tmpdir)
            report = auditor.run()
            assert isinstance(report, VerificationReport)
            assert report.overall_score >= 0
            assert len(report.categories) == 10

    def test_full_run_with_source(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("def valid():\n    return 42\n")
            path = f.name
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                auditor = SelfChecker(build_dir=tmpdir)
                report = auditor.run(payload_path=path)
                assert report.overall_score >= 0
                assert "source" in report.categories
                assert report.categories["source"].score > 0
        finally:
            os.unlink(path)


class TestReporter:
    """
    Tests for markdown and JSON report generation and file writing.
    """
    def test_generate_markdown_report(self):
        from scripts.self_check.reporter import generate_markdown_report
        report = VerificationReport(
            timestamp="2025-06-01T12:00:00Z",
            overall_score=75.0,
            overall_grade="C",
            categories={
                "source": VerificationCategory(
                    name="source", score=80, max_score=100,
                    findings=[VerificationFinding("source", "major", "Test finding", "Description", "Fix it")],
                ),
            },
            total_findings=1, critical_findings=0, major_findings=1, minor_findings=0,
        )
        md = generate_markdown_report(report)
        assert "SECURITY SELF-AUDIT REPORT" in md
        assert "75.0" in md
        assert "Test finding" in md

    def test_generate_json_report(self):
        from scripts.self_check.reporter import generate_json_report
        report = VerificationReport(
            timestamp="now", overall_score=80.0, overall_grade="B",
            total_findings=0, critical_findings=0, major_findings=0, minor_findings=0,
        )
        d = generate_json_report(report)
        assert d["overall_score"] == 80.0
        assert d["overall_grade"] == "B"

    def test_write_reports(self):
        from scripts.self_check.reporter import write_reports
        report = VerificationReport(
            timestamp="now", overall_score=90.0, overall_grade="A",
            total_findings=0, critical_findings=0, major_findings=0, minor_findings=0,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            write_reports(report, tmpdir)
            assert os.path.isfile(os.path.join(tmpdir, "security_audit.md"))
            assert os.path.isfile(os.path.join(tmpdir, "security_audit.json"))
            with open(os.path.join(tmpdir, "security_audit.json")) as f:
                data = json.load(f)
            assert data["overall_score"] == 90.0
