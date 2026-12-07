"""
test_adversarial_bench.py

Tests for Adversarial Benchmark Generator (Feature 175).

Test coverage:
- Positive tests verify generation for all target systems, attack types, suite execution
- Negative tests verify invalid code, failing pipelines, empty suites
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from scripts.adversarial_bench import (
    AdversarialBenchGenerator,
    AdversarialTargetRunner,
    AdversarialTest,
    AdversarialSuite,
    AdversarialTestSuite,
    TargetExecution,
    generate_adversarial_tests,
    run_adversarial_suite,
)


class _ScriptedRunner(AdversarialTargetRunner):
    """Controlled target double for classification tests only."""

    def __init__(self, result=None, exception=None):
        self.result = result
        self.exception = exception

    def execute(self, test):
        if self.exception is not None:
            raise self.exception
        return self.result


class TestAdversarialTest:
    """
    TestAdversarialTest
    
    Positive test cases for adversarial.
    """
    def test_dataclass_defaults(self):
        t = AdversarialTest(
            test_id="ADV-0001",
            target_system="proof",
            attack_type="bypass",
            source_code="x = 1",
            expected_failure="test fails",
        )
        assert t.test_id == "ADV-0001"
        assert t.target_system == "proof"
        assert t.attack_type == "bypass"
        assert t.source_code == "x = 1"
        assert t.expected_failure == "test fails"
        assert t.actual_result is None
        assert t.severity == "medium"

    def test_dataclass_all_fields(self):
        t = AdversarialTest(
            test_id="ADV-0002",
            target_system="watermark",
            attack_type="overload",
            source_code="def f(): pass",
            expected_failure="wm fails",
            actual_result="vuln found",
            severity="critical",
        )
        assert t.actual_result == "vuln found"
        assert t.severity == "critical"


class TestAdversarialSuite:
    """
    TestAdversarialSuite
    
    Positive test cases for adversarialsuite.
    """
    def test_dataclass_defaults(self):
        s = AdversarialSuite()
        assert s.tests == []
        assert s.total == 0
        assert s.vulnerabilities_found == 0
        assert s.failing_targets == []
        assert s.timestamp == ""

    def test_dataclass_with_values(self):
        t = AdversarialTest(
            test_id="ADV-0001", target_system="proof",
            attack_type="bypass", source_code="x=1",
            expected_failure="fail",
        )
        s = AdversarialSuite(
            tests=[t],
            total=1,
            vulnerabilities_found=1,
            failing_targets=["proof"],
            timestamp="2025-01-01T00:00:00",
        )
        assert len(s.tests) == 1
        assert s.total == 1
        assert s.vulnerabilities_found == 1


class TestAdversarialBenchGenerator:
    """
    TestAdversarialBenchGenerator
    
    Positive test cases for adversarialbenchgenerator.
    """
    def test_generate_for_proofs(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_proofs()
        assert len(tests) >= 3
        for t in tests:
            assert t.target_system == "proof"
            assert t.test_id.startswith("PROOF")
            assert len(t.source_code) > 0
            assert len(t.expected_failure) > 0

    def test_generate_for_watermark(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_watermark()
        assert len(tests) >= 3
        for t in tests:
            assert t.target_system == "watermark"
            assert t.test_id.startswith("WM")

    def test_generate_for_coverage(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_coverage()
        assert len(tests) >= 3
        for t in tests:
            assert t.target_system == "coverage"
            assert t.test_id.startswith("COV")

    def test_generate_for_synthesis(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_synthesis()
        assert len(tests) >= 3
        for t in tests:
            assert t.target_system == "synthesis"
            assert t.test_id.startswith("SYNTH")

    def test_generate_for_leakage(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_leakage()
        assert len(tests) >= 3
        for t in tests:
            assert t.target_system == "leakage"
            assert t.test_id.startswith("LEAK")

    def test_generate_all_default(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all()
        assert len(tests) == 20
        systems = set(t.target_system for t in tests)
        assert "proof" in systems
        assert "watermark" in systems
        assert "coverage" in systems
        assert "synthesis" in systems
        assert "leakage" in systems

    def test_generate_all_custom_count(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=10)
        assert len(tests) == 10

    def test_generate_all_large_count(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=100)
        assert len(tests) == 100

    def test_generate_all_all_attack_types(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=50)
        attack_types = set(t.attack_type for t in tests)
        expected = {"bypass", "confuse", "overload", "edge_case", "pathological"}
        for at in expected:
            assert at in attack_types, f"Missing attack type: {at}"

    def test_unique_ids(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=50)
        ids = [t.test_id for t in tests]
        assert len(ids) == len(set(ids))

    def test_severity_present(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=20)
        for t in tests:
            assert t.severity in ("low", "medium", "high", "critical")

    def test_source_code_compiles(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=20)
        for t in tests:
            try:
                compile(t.source_code, f"<{t.test_id}>", "exec")
            except SyntaxError as e:
                pytest.fail(f"Syntax error in {t.test_id}: {e}")

    def test_proofs_deeply_nested(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_proofs()
        nested = [t for t in tests if "deeply_nested" in t.source_code or "nested" in t.test_id]
        assert len(nested) >= 1
        code = nested[0].source_code
        assert "((" in code or "nested" in code

    def test_watermark_short_functions(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_watermark()
        short = [t for t in tests if t.attack_type == "bypass"]
        for t in short:
            assert len(t.source_code.strip()) < 200

    def test_coverage_thousand_blocks(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_for_coverage()
        overload = [t for t in tests if t.attack_type == "overload"]
        assert len(overload) >= 1
        assert "thousand_blocks" in overload[0].source_code or "_state" in overload[0].source_code


class TestAdversarialTestSuite:
    """
    TestAdversarialTestSuite
    
    Positive test cases for adversarialsuite.
    """
    def test_suite_load_tests(self):
        gen = AdversarialBenchGenerator(seed=42)
        suite = AdversarialTestSuite()
        suite.load_tests(gen, count=15)
        assert len(suite.tests) == 15

    def test_run_test_execution(self):
        t = AdversarialTest(
            test_id="ADV-TEST", target_system="proof",
            attack_type="bypass", source_code="x = 42",
            expected_failure="none",
        )
        suite = AdversarialTestSuite()
        result = suite.run_test(t)
        assert result["test_id"] == "ADV-TEST"
        assert result["actual_result"] is not None

    def test_run_test_with_invalid_code(self):
        # LA-1499: malformed test input is harness invalidity, NOT a
        # target-system vulnerability.
        t = AdversarialTest(
            test_id="ADV-BAD", target_system="proof",
            attack_type="bypass", source_code="this is not valid python {{{",
            expected_failure="syntax error",
        )
        suite = AdversarialTestSuite()
        result = suite.run_test(t)
        assert result["vulnerability_detected"] is False, \
            "invalid test code must not feed the vulnerability report"
        assert result["error"] is not None
        assert "invalid-input" in result["actual_result"]

    def test_resource_exhaustion_is_vulnerability(self):
        # positive control: the probed vulnerability class still counts when
        # the real target runner raises it.  The input itself is not exec'd.
        t = AdversarialTest(
            test_id="ADV-RECURSE", target_system="proof",
            attack_type="exhaustion",
            source_code="def f():\n    return 1\n",
            expected_failure="recursion blowout",
        )
        suite = AdversarialTestSuite(target_runner=_ScriptedRunner(exception=RecursionError("blowout")))
        result = suite.run_test(t)
        assert result["vulnerability_detected"] is True, \
            "recursion exhaustion is the probed vulnerability class"
        assert result["outcome"] == "vulnerable"

    def test_run_test_with_controlled_target_double(self):
        t = AdversarialTest(
            test_id="ADV-PIPE", target_system="synthesis",
            attack_type="bypass", source_code="VALUE = 42",
            expected_failure="none",
        )
        suite = AdversarialTestSuite(target_runner=_ScriptedRunner(result=42))
        result = suite.run_test(t)
        assert result["actual_result"] == "42"
        assert result["evidence_model"] == "injected-target-runner-test-double"

    def test_run_test_with_failing_target(self):
        t = AdversarialTest(
            test_id="ADV-FAIL", target_system="leakage",
            attack_type="bypass", source_code="x = 1",
            expected_failure="target fails",
        )
        suite = AdversarialTestSuite(target_runner=_ScriptedRunner(exception=RuntimeError("target crashed")))
        result = suite.run_test(t)
        # LA-307 classification: a target raising an ordinary exception
        # is rejection/harness failure, not a vulnerability.  Only
        # resource exhaustion (Timeout/Memory/Recursion) is the probed
        # vulnerability class.
        assert result["vulnerability_detected"] is False
        assert "rejected" in result["actual_result"]

    def test_run_all(self):
        gen = AdversarialBenchGenerator(seed=42)
        suite = AdversarialTestSuite()
        suite.load_tests(gen, count=10)
        result = suite.run_all()
        assert isinstance(result, AdversarialSuite)
        assert result.total == 10
        assert result.timestamp != ""
        assert result.evidence_model == "real-target-execution-v1"
        assert result.evidence_authoritative is True
        assert result.target_runner == "RealAdversarialTargetRunner"

    def test_get_vulnerabilities_before_run(self):
        suite = AdversarialTestSuite()
        assert suite.get_vulnerabilities() == []

    def test_get_vulnerabilities_after_run(self):
        # LA-1499: invalid input must not appear in the vulnerability
        # report; a genuine target-resource exhaustion vulnerability must.
        invalid = AdversarialTest(
            test_id="ADV-INVALID", target_system="proof",
            attack_type="bypass", source_code="invalid {{{ code",
            expected_failure="syntax error",
        )
        genuine = AdversarialTest(
            test_id="ADV-EXHAUST", target_system="proof",
            attack_type="exhaustion",
            source_code="def f():\n    return 1\n",
            expected_failure="recursion blowout",
        )

        class _SelectiveRunner(AdversarialTargetRunner):
            def execute(self, test):
                if test.test_id == "ADV-EXHAUST":
                    raise RecursionError("target recursion blowout")
                return TargetExecution(outcome="resisted", actual_result="measured")

        suite = AdversarialTestSuite(target_runner=_SelectiveRunner())
        suite.tests = [invalid, genuine]
        suite.run_all()
        vulns = suite.get_vulnerabilities()
        vuln_ids = [v.get("test_id") for v in vulns]
        assert "ADV-EXHAUST" in vuln_ids
        assert "ADV-INVALID" not in vuln_ids, \
            "invalid test code must not feed the vulnerability report"

    def test_generate_report_structure(self):
        gen = AdversarialBenchGenerator(seed=42)
        suite = AdversarialTestSuite()
        suite.load_tests(gen, count=15)
        suite.run_all()
        report = suite.generate_report()
        assert "timestamp" in report
        assert "total_tests" in report
        assert report["total_tests"] == 15
        assert "vulnerabilities_found" in report
        assert "vulnerability_rate" in report
        assert "by_system" in report
        assert "total_elapsed_ms" in report
        assert report["evidence_model"] == "real-target-execution-v1"
        assert report["evidence_authoritative"] is True
        assert report["target_runner"] == "RealAdversarialTargetRunner"
        assert "outcomes" in report

    def test_generate_report_by_system(self):
        gen = AdversarialBenchGenerator(seed=42)
        suite = AdversarialTestSuite()
        suite.load_tests(gen, count=20)
        suite.run_all()
        report = suite.generate_report()
        for system in ("proof", "watermark", "coverage", "synthesis", "leakage"):
            assert system in report["by_system"]
            sys_data = report["by_system"][system]
            assert "total" in sys_data
            assert "vulnerabilities" in sys_data
            assert "average_elapsed_ms" in sys_data
        for record in suite.results:
            assert record["actual_result"] != "executed", \
                "LA-1500: bare interpreter execution is not target-system evidence"
            evidence = record["target_evidence"]
            assert evidence.get("entrypoint"), record
            assert evidence["entrypoint"] != "input-validation"
            assert record["evidence_model"] == "real-target-execution-v1"

    def test_generate_report_no_results(self):
        suite = AdversarialTestSuite()
        report = suite.generate_report()
        assert "error" in report


class TestRealTargetExecution:
    """LA-1500: generated cases exercise the real target implementations."""

    @staticmethod
    def _case(kind: str) -> AdversarialTest:
        gen = AdversarialBenchGenerator(seed=42)
        return {
            "proof": gen.generate_for_proofs,
            "watermark": gen.generate_for_watermark,
            "coverage": gen.generate_for_coverage,
            "synthesis": gen.generate_for_synthesis,
            "leakage": gen.generate_for_leakage,
        }[kind]()[0]

    def test_proof_verifier_controls_are_real(self):
        suite = AdversarialTestSuite()
        record = suite.run_test(self._case("proof"))
        evidence = record["target_evidence"]
        assert evidence["entrypoint"] == "SemanticPreservationProver.prove_equivalence"
        assert evidence["positive_control"] == "formatting-normalized identical AST"
        assert evidence["negative_control_constructed"] is True
        assert "equivalent" in evidence["positive"]
        assert "equivalent" in evidence["negative"]
        if evidence["negative"]["equivalent"] is True:
            assert record["vulnerability_detected"] is True, \
                "a certified semantic negative control must count as a real proof vulnerability"

    def test_watermark_extractor_and_verifier_roundtrip(self):
        suite = AdversarialTestSuite()
        record = suite.run_test(self._case("watermark"))
        evidence = record["target_evidence"]
        assert evidence["entrypoint"] == "semantic_watermark.embed/extract/verify"
        assert evidence["correct_verify"] is True
        assert evidence["extracted_matches"] is True
        assert evidence["wrong_message_accepted"] is False
        assert record["outcome"] == "resisted"
        assert record["vulnerability_detected"] is False

    def test_coverage_analyzer_structure_and_no_fabrication(self):
        suite = AdversarialTestSuite()
        record = suite.run_test(self._case("coverage"))
        evidence = record["target_evidence"]
        assert evidence["entrypoint"] == "scan_ir_module + generate_coverage_map"
        assert evidence["scanned_functions"] == evidence["function_count"] == 1
        # The first coverage attack is the 2000-branch overload case.  The
        # scanner must measure that real shape rather than compile-only text.
        assert max(evidence["block_counts"].values()) > 1000
        assert evidence["scan_mismatches"] == []
        assert evidence["coverage_without_positive_evidence"] is False
        assert record["outcome"] == "resisted"

    def test_synthesis_engine_receives_source_derived_constraints(self):
        suite = AdversarialTestSuite()
        record = suite.run_test(self._case("synthesis"))
        evidence = record["target_evidence"]
        assert evidence["entrypoint"] == "SynthesisEngine.solve_optimization"
        derivation = evidence["constraint_derivation"]
        assert derivation["instruction_count"] > 0
        assert set(evidence["targets"]) == {"target_security", "max_overhead", "max_size"}
        assert evidence["plan"]["expected_security_score"] >= 0.0
        if evidence["violations"] and not evidence["plan"]["constraint_status"].startswith("INFEASIBLE"):
            assert record["vulnerability_detected"] is True, \
                "silent constraint violation is the measured synthesis vulnerability"

    def test_leakage_scorer_exact_and_rename_controls(self):
        suite = AdversarialTestSuite()
        record = suite.run_test(self._case("leakage"))
        evidence = record["target_evidence"]
        assert evidence["entrypoint"] == "compute_sli"
        assert evidence["exact_control"]["overall_sli"] >= 99.0
        assert evidence["exact_control"]["inconclusive"] is False
        assert evidence["weak_rename_control"]["overall_sli"] >= 50.0
        assert evidence["invalid_reports"] == []
        assert record["outcome"] == "resisted"

    def test_injected_runner_report_is_not_authoritative_evidence(self):
        suite = AdversarialTestSuite(target_runner=_ScriptedRunner(result="ok"))
        suite.tests = [AdversarialTest(
            "ADV-DOUBLE", "proof", "edge_case", "x = 1\n", "none",
        )]
        suite.run_all()
        report = suite.generate_report()
        assert report["evidence_model"] == "injected-target-runner-test-double"
        assert report["evidence_authoritative"] is False


class TestModuleLevelFunctions:
    """
    TestModuleLevelFunctions
    
    Positive test cases for modulelevelfunctions.
    """
    def test_generate_adversarial_tests(self):
        tests = generate_adversarial_tests(count=12)
        assert len(tests) == 12

    def test_run_adversarial_suite(self):
        gen = AdversarialBenchGenerator(seed=42)
        tests = gen.generate_all(count=8)
        result = run_adversarial_suite(tests)
        assert isinstance(result, AdversarialSuite)
        assert result.total == 8

    def test_module_export(self):
        from scripts.adversarial_bench import (
            AdversarialBenchGenerator,
            AdversarialTest,
            AdversarialSuite,
            generate_adversarial_tests,
            run_adversarial_suite,
        )
        assert AdversarialBenchGenerator is not None
        assert AdversarialTest is not None
        assert AdversarialSuite is not None
        assert callable(generate_adversarial_tests)
        assert callable(run_adversarial_suite)
