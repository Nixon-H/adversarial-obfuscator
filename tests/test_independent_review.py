"""
test_independent_audit.py

Tests for Independent Audit (Feature 182).

Test coverage:
- Positive tests verify reachability, proof, benchmark, evidence, and claim audits
- Negative tests verify missing directories, unreferenced phases, no-claim code
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.independent_review.reviewer import IndependentReviewer, independent_review


# =========================================================================
# Reachability Audit Tests
# =========================================================================

class TestIndependentReviewReachability:
    """
    TestIndependentReviewReachability
    
    Positive test cases for independentauditreachability.
    """
    def test_reachability_live_scan_returns_structured_rows(self):
        """The live-tree smoke check must not require a dirty repository."""
        reviewer = IndependentReviewer()
        findings = reviewer.check_reachability()
        assert isinstance(findings, list)
        assert all("phase" in f or "issue" in f for f in findings)

    def test_reachability_controlled_positive_and_negative(self, tmpdir):
        """LA-1474: detection is proven on controlled wiring, not live dirt."""
        scripts_dir = os.path.join(tmpdir, "scripts")
        stage_dir = os.path.join(scripts_dir, "stages")
        os.makedirs(stage_dir)
        with open(os.path.join(scripts_dir, "build.py"), "w") as f:
            f.write(
                "from scripts.stages.stage01_real import stage_real\n"
                "stage_real()\n"
            )
        with open(os.path.join(stage_dir, "stage01_real.py"), "w") as f:
            f.write("def stage_real():\n    return 1\n")
        with open(os.path.join(stage_dir, "stage02_orphan.py"), "w") as f:
            f.write("def stage_orphan():\n    return 2\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts_dir
        rows = {row["phase"]: row for row in reviewer.check_reachability()}
        assert rows["stage01_real"]["reachable"] is True
        assert rows["stage02_orphan"]["reachable"] is False

    def test_reachability_returns_list(self):
        reviewer = IndependentReviewer()
        findings = reviewer.check_reachability()
        assert isinstance(findings, list)
        for f in findings:
            assert "phase" in f or "issue" in f


# =========================================================================
# Proof Audit Tests
# =========================================================================

class TestIndependentReviewProofs:
    """
    TestIndependentReviewProofs
    
    Positive test cases for independentauditproofs.
    """
    def test_proof_audit_returns_list(self):
        reviewer = IndependentReviewer()
        findings = reviewer.check_proofs()
        assert isinstance(findings, list)

    def test_proof_audit_has_detail_field(self):
        reviewer = IndependentReviewer()
        findings = reviewer.check_proofs()
        for f in findings:
            assert "detail" in f or "issue" in f


# =========================================================================
# Benchmark Audit Tests
# =========================================================================

class TestIndependentReviewBenchmarks:
    """
    TestIndependentReviewBenchmarks
    
    Positive test cases for independentauditbenchmarks.
    """
    def test_benchmark_audit_returns_list(self):
        reviewer = IndependentReviewer()
        findings = reviewer.check_benchmarks()
        assert isinstance(findings, list)

    def test_benchmark_audit_has_assertions_field(self):
        reviewer = IndependentReviewer()
        findings = reviewer.check_benchmarks()
        for f in findings:
            if "exists" in f:
                assert "has_assertions" in f or "issue" in f


# =========================================================================
# Evidence Audit Tests
# =========================================================================

class TestIndependentReviewEvidence:
    """
    TestIndependentReviewEvidence
    
    Positive test cases for independentauditevidence.
    """
    def test_evidence_checks_build_dir(self):
        """LA-1475: positive and negative controls are both explicit."""
        with tempfile.TemporaryDirectory() as tmpdir:
            reviewer = IndependentReviewer(root_dir=tmpdir)
            reviewer.build_dir = tmpdir
            with open(os.path.join(tmpdir, "report.json"), "w") as f:
                f.write(json.dumps({"test": 1}))
            positive = reviewer.check_evidence()
            assert any(
                f.get("file", "").endswith("report.json")
                and f.get("json_parses") is True
                and f.get("non_empty") is True
                for f in positive), positive

            os.remove(os.path.join(tmpdir, "report.json"))
            negative = reviewer.check_evidence()
            assert not any(
                f.get("file", "").endswith((".json", ".md", ".txt"))
                for f in negative), negative

    def test_evidence_shows_size(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            report = os.path.join(tmpdir, "report.json")
            with open(report, "w") as f:
                f.write(json.dumps({"test": 1}))
            reviewer = IndependentReviewer(root_dir=tmpdir)
            os.makedirs(os.path.join(tmpdir, "scripts"), exist_ok=True)
            reviewer.build_dir = tmpdir
            findings = reviewer.check_evidence()
            assert len(findings) >= 1
            assert findings[0]["size_bytes"] > 0


# =========================================================================
# Claims Audit Tests
# =========================================================================

class TestIndependentReviewClaims:
    """
    TestIndependentReviewClaims
    
    Positive test cases for independentauditclaims.
    """
    def test_claim_verification_scans_scripts(self):
        reviewer = IndependentReviewer()
        findings = reviewer.check_claims()
        assert isinstance(findings, list)

    def test_claim_verification_detects_keywords(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        fake = os.path.join(scripts_dir, "fake.py")
        with open(fake, "w") as f:
            f.write("# this is 100% secure and unbreakable\nx = 1\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts_dir
        findings = reviewer.check_claims()
        assert any("100%" in str(f) for f in findings)
        assert any("secure" in str(f) for f in findings)

    def test_claim_verification_no_false_positives(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        clean = os.path.join(scripts_dir, "clean.py")
        with open(clean, "w") as f:
            f.write("x = 42\ny = x + 1\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts_dir
        findings = reviewer.check_claims()
        assert len(findings) == 0


# =========================================================================
# Top-Level Function Tests
# =========================================================================

class TestIndependentReviewTopLevel:
    """
    TestIndependentReviewTopLevel
    
    Positive test cases for independentaudittoplevel.
    """
    def test_independent_audit_returns_dict(self):
        result = independent_review()
        assert isinstance(result, dict)
        for key in ("reachability_review", "proof_review", "benchmark_review", "evidence_review", "claim_verification"):
            assert key in result, f"Missing key: {key}"
            assert isinstance(result[key], list), f"{key} should be a list"

    def test_independent_audit_all_keys_present(self):
        result = independent_review()
        expected_keys = {"reachability_review", "proof_review", "benchmark_review", "evidence_review", "claim_verification"}
        # LA-615: provenance keys are additive truth-in-labeling metadata.
        provenance_keys = {"independence", "evidence_basis"}
        assert set(result.keys()) == expected_keys | provenance_keys
        assert result["independence"] == "internal_self_review_not_independent"


# =========================================================================
# Auditor Class Tests
# =========================================================================

class TestIndependentRevieworClass:
    """
    TestIndependentRevieworClass
    
    Positive test cases for independentauditorclass.
    """
    def test_init_with_root(self):
        reviewer = IndependentReviewer(root_dir="/tmp")
        assert reviewer.root == "/tmp"

    def test_init_default_root(self):
        reviewer = IndependentReviewer()
        assert os.path.isdir(reviewer.scripts_dir)

    def test_check_reachability_no_build_py(self, tmpdir):
        scripts = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts)
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts
        findings = reviewer.check_reachability()
        assert any("not found" in str(f.get("issue", "")) for f in findings)


# =========================================================================
# Negative Tests
# =========================================================================

class TestReachabilityNegative:
    """
    TestReachabilityNegative
    
    Negative test cases — exercises error handling and edge cases for reachabilitynegative.
    """
    def test_reachability_unreferenced_phase(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        build_py = os.path.join(scripts_dir, "build.py")
        with open(build_py, "w") as f:
            f.write("x = 1\n")
        stage_dir = os.path.join(scripts_dir, "stages")
        os.makedirs(stage_dir)
        unreachable = os.path.join(stage_dir, "stage_ghost.py")
        with open(unreachable, "w") as f:
            f.write("def stage_ghost():\n    pass\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts_dir
        findings = reviewer.check_reachability()
        ghost_findings = [f for f in findings if "ghost" in str(f)]
        assert len(ghost_findings) >= 1
        assert not ghost_findings[0]["reachable"]


class TestProofReviewNegative:
    """
    TestProofReviewNegative
    
    Negative test cases — exercises error handling and edge cases for proofauditnegative.
    """
    def test_proof_audit_no_proofs_dir(self, tmpdir):
        reviewer = IndependentReviewer(root_dir=tmpdir)
        findings = reviewer.check_proofs()
        assert any("missing" in str(f.get("issue", "")) for f in findings)

    def test_proof_audit_no_proof_logic(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        proofs_dir = os.path.join(scripts_dir, "proofs")
        os.makedirs(proofs_dir)
        stub = os.path.join(proofs_dir, "stub.py")
        with open(stub, "w") as f:
            f.write("x = 1\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts_dir
        findings = reviewer.check_proofs()
        assert len(findings) >= 1
        assert not any(f.get("has_proof_logic", True) for f in findings if "stub" in f.get("file", ""))


class TestBenchmarkNegative:
    """
    TestBenchmarkNegative
    
    Negative test cases — exercises error handling and edge cases for benchmarknegative.
    """
    def test_benchmark_missing_tests_dir(self, tmpdir):
        reviewer = IndependentReviewer(root_dir=tmpdir)
        findings = reviewer.check_benchmarks()
        assert any("missing" in str(f.get("issue", "")) for f in findings)

    def test_benchmark_no_assertions(self, tmpdir):
        tests_dir = os.path.join(tmpdir, "tests")
        os.makedirs(tests_dir)
        bench_file = os.path.join(tests_dir, "bench_empty.py")
        with open(bench_file, "w") as f:
            f.write("def bench_nothing():\n    pass\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.tests_dir = tests_dir
        findings = reviewer.check_benchmarks()
        matching = [f for f in findings if "bench_empty" in f.get("file", "")]
        assert len(matching) >= 1
        assert not matching[0]["has_assertions"]


class TestClaimVerificationNegative:
    """
    TestClaimVerificationNegative
    
    Negative test cases — exercises error handling and edge cases for claimauditnegative.
    """
    def test_claim_no_claims_in_clean_code(self, tmpdir):
        scripts_dir = os.path.join(tmpdir, "scripts")
        os.makedirs(scripts_dir)
        clean = os.path.join(scripts_dir, "clean.py")
        with open(clean, "w") as f:
            f.write("def add(a, b):\n    return a + b\n")
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.scripts_dir = scripts_dir
        findings = reviewer.check_claims()
        assert len(findings) == 0


class TestEvidenceNegative:
    """
    TestEvidenceNegative
    
    Negative test cases — exercises error handling and edge cases for evidencenegative.
    """
    def test_evidence_empty_build_dir(self, tmpdir):
        reviewer = IndependentReviewer(root_dir=tmpdir)
        reviewer.build_dir = tmpdir
        findings = reviewer.check_evidence()
        assert len(findings) == 0
