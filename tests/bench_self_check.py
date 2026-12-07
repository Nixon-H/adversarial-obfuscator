"""
bench_self_audit.py

Benchmarks for Self-Audit Agent (Feature 180).

Measures source audit, test audit, and full run performance.
"""
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))



def _write_attested_claims_fixture(tmpdir):
    """Build a structurally consistent claims report + backing ledger.

    LA-1563 hardened check_claims to reject bare aggregate JSON: genuine
    provenance requires the evidence_ledger.json witness rows, real artifact
    files whose sha256 matches the rows, and internally consistent counts.
    """
    import hashlib
    artifact = os.path.join(tmpdir, "witness_artifact.bin")
    payload = b"attested witness payload"
    with open(artifact, "wb") as fh:
        fh.write(payload)
    digest = hashlib.sha256(payload).hexdigest()
    claims = {"claim-vm-dispatch": {"text": "vm dispatch active"}}
    evidence = {"claim-vm-dispatch": [
        {"evidence_path": artifact, "evidence_hash": digest, "verified": True},
    ]}
    with open(os.path.join(tmpdir, "evidence_ledger.json"), "w") as f:
        json.dump({"claims": claims, "evidence": evidence}, f)
    return {
        "total_claims": 1,
        "total_evidence": 1,
        "verified_evidence": 1,
        "coverage_pct": 100.0,
        "unverified_claims": [],
    }

class TestSelfCheckBenchmarks:
    @pytest.fixture
    def auditor(self):
        from scripts.self_check.checker import SelfChecker
        return SelfChecker()

    @pytest.fixture
    def temp_source(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write("import sys\n\ndef compute(x, y):\n    return x * y + 42\n\n")
            path = f.name
        yield path
        if os.path.exists(path):
            os.unlink(path)

    def test_bench_full_run_no_source(self, benchmark, auditor):
        result = benchmark(auditor.run)
        assert result is not None
        assert result.overall_score >= 0

    def test_bench_full_run_with_source(self, benchmark, auditor, temp_source):
        result = benchmark(auditor.run, temp_source)
        assert result is not None
        assert result.overall_score >= 0

    def test_bench_source_audit(self, benchmark, auditor, temp_source):
        cat = benchmark(auditor.scan_source, temp_source)
        assert cat.score >= 0

    def test_bench_source_missing(self, benchmark, auditor):
        cat = benchmark(auditor.scan_source, "/nonexistent.py")
        assert cat.score == 0.0

    def test_bench_tests_audit(self, benchmark, auditor):
        cat = benchmark(auditor.scan_tests)
        assert cat.max_score > 0

    def test_bench_reachability_audit(self, benchmark, auditor):
        report = {
            "total_features": 200,
            "reachable": list(range(150)),
            "partially_reachable": list(range(30)),
            "unreachable": list(range(20)),
        }
        cat = benchmark(auditor.check_reachability, report)
        assert cat.score >= 0

    def test_bench_reachability_no_report(self, benchmark, auditor):
        auditor.build_dir = "/tmp/nonexistent_bench_xyz"
        cat = benchmark(auditor.check_reachability)
        assert cat.score == 0.0

    def test_bench_proofs_with_certs(self, benchmark, auditor):
        with tempfile.TemporaryDirectory() as tmpdir:
            proofs_dir = os.path.join(tmpdir, "proofs", "vm")
            os.makedirs(proofs_dir)
            for i in range(20):
                with open(os.path.join(proofs_dir, f"proof_{i}.json"), "w") as f:
                    json.dump({"validated": i % 3 != 0, "equivalent": i % 3 != 0}, f)
            auditor.build_dir = tmpdir
            cat = benchmark(auditor.check_proofs)
            assert cat.score >= 0

    def test_bench_proofs_no_dir(self, benchmark, auditor):
        auditor.build_dir = "/tmp/nonexistent_bench_xyz"
        cat = benchmark(auditor.check_proofs)
        assert cat.score == 0.0

    def test_bench_metrics_good(self, benchmark, auditor):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "metrics_report.json"), "w") as f:
                json.dump({"overall": 0.92, "scores": {"resilience": 0.95}}, f)
            auditor.build_dir = tmpdir
            cat = benchmark(auditor.check_metrics)
            assert cat.score > 50

    def test_bench_metrics_no_report(self, benchmark, auditor):
        auditor.build_dir = "/tmp/nonexistent_bench_xyz"
        cat = benchmark(auditor.check_metrics)
        assert cat.score == 0.0

    def test_bench_claims_audit(self, benchmark, auditor):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "evidence_report.json"), "w") as f:
                json.dump(_write_attested_claims_fixture(tmpdir), f)
            auditor.build_dir = tmpdir
            cat = benchmark(auditor.check_claims)
            assert cat.score > 70

    def test_bench_debt_audit(self, benchmark, auditor):
        cat = benchmark(auditor.check_debt)
        assert cat.max_score == 100

    def test_bench_assumptions_good(self, benchmark, auditor):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "assumption_report.json"), "w") as f:
                json.dump({
                    "assumptions": (
                        [{"feature": "vm", "assumption": "dispatch active",
                          "assumption_type": "runtime", "checked_at_runtime": True,
                          "satisfied": True, "evidence": "witness", "required": True}
                         for _ in range(48)]
                        + [{"feature": "cfg", "assumption": "flattened",
                            "assumption_type": "runtime", "checked_at_runtime": True,
                            "satisfied": False, "evidence": "witness", "required": False}]
                        + [{"feature": "tee", "assumption": "probe",
                            "assumption_type": "runtime", "checked_at_runtime": True,
                            "satisfied": None, "evidence": "witness", "required": False}]),
                    "total_count": 50,
                    "satisfied_count": 48,
                    "unsatisfied_count": 1,
                    "unknown_count": 1,
                    "critical_unsatisfied": [],
                }, f)
            auditor.build_dir = tmpdir
            cat = benchmark(auditor.check_assumptions)
            assert cat.score > 50

    def test_bench_reality_good(self, benchmark, auditor):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "reality_report.json"), "w") as f:
                json.dump({
                    "overall_reality_score": 88.0,
                    "grade": "B",
                    "critical_gaps": [],
                    "feature_scores": {
                        "vm_dispatch": {
                            "implemented_score": 90.0, "reachability_score": 88.0,
                            "runtime_execution_score": 86.0, "attack_impact_score": 88.0,
                            "reality_score": 88.0, "evidence_count": 4,
                            "missing_evidence": [],
                        },
                    },
                }, f)
            auditor.build_dir = tmpdir
            cat = benchmark(auditor.check_reality)
            assert cat.score > 70

    def test_bench_markdown_report(self, benchmark):
        from scripts.self_check import VerificationReport, VerificationCategory, VerificationFinding
        from scripts.self_check.reporter import generate_markdown_report
        findings = [VerificationFinding("source", "major", f"Finding {i}", "desc", "fix") for i in range(50)]
        cat = VerificationCategory(name="source", score=75, max_score=100, findings=findings)
        report = VerificationReport(
            timestamp="now", overall_score=75.0, overall_grade="C",
            categories={"source": cat},
            total_findings=50, critical_findings=5, major_findings=30, minor_findings=15,
        )
        md = benchmark(generate_markdown_report, report)
        assert "SECURITY SELF-AUDIT REPORT" in md

    def test_bench_json_report(self, benchmark):
        from scripts.self_check import VerificationReport, VerificationCategory, VerificationFinding
        from scripts.self_check.reporter import generate_json_report
        findings = [VerificationFinding("source", "major", f"Finding {i}", "desc", "fix") for i in range(50)]
        cat = VerificationCategory(name="source", score=75, max_score=100, findings=findings)
        report = VerificationReport(
            timestamp="now", overall_score=75.0, overall_grade="C",
            categories={"source": cat},
            total_findings=50, critical_findings=5, major_findings=30, minor_findings=15,
        )
        d = benchmark(generate_json_report, report)
        assert d["overall_score"] == 75.0

    def test_bench_write_reports(self, benchmark):
        from scripts.self_check import VerificationReport, VerificationCategory, VerificationFinding
        from scripts.self_check.reporter import write_reports
        findings = [VerificationFinding("source", "major", "F", "desc", "fix") for _ in range(10)]
        cat = VerificationCategory(name="source", score=80, max_score=100, findings=findings)
        report = VerificationReport(
            timestamp="now", overall_score=80.0, overall_grade="B",
            categories={"source": cat},
            total_findings=10, critical_findings=1, major_findings=5, minor_findings=4,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            benchmark(write_reports, report, tmpdir)
            assert os.path.isfile(os.path.join(tmpdir, "security_audit.md"))
            assert os.path.isfile(os.path.join(tmpdir, "security_audit.json"))
