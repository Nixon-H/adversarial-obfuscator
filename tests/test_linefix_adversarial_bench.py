"""LA-290/LA-1500: adversarial bench executes real target systems.

LA-290 removed the bare-interpreter measurement.  LA-1500 closes the remaining
generic-callback seam: the stage uses the suite's real target runner, and the
runner dispatches to the proof verifier, watermark embedder/extractor,
coverage analyzer, synthesis engine, and leakage scorer.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_stage_has_no_generic_pipeline_callback():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_adversarial_bench.py"), encoding="utf-8").read()
    assert "_pipeline_probe" not in src
    assert "run_all(pipeline" not in src
    assert "suite.run_all()" in src
    assert "real proof verifier" in src


def test_public_suite_has_no_generic_run_all_callback():
    src = open(os.path.join(ROOT, "scripts", "adversarial_bench",
                            "suite.py"), encoding="utf-8").read()
    assert "def run_all(self)" in src
    assert "pipeline: Optional[Callable]" not in src
    assert "exec(compiled" not in src


def test_real_runner_dispatches_to_named_real_targets():
    src = open(os.path.join(ROOT, "scripts", "adversarial_bench",
                            "targets.py"), encoding="utf-8").read()
    for symbol in (
        "SemanticPreservationProver.prove_equivalence",
        "semantic_watermark.embed/extract/verify",
        "scan_ir_module + generate_coverage_map",
        "SynthesisEngine.solve_optimization",
        "compute_sli",
    ):
        assert symbol in src, symbol


def test_real_runner_actually_measures_one_case_per_target():
    """Executable integration evidence: no compile-only or bare-exec result."""
    from scripts.adversarial_bench.generator import AdversarialBenchGenerator
    from scripts.adversarial_bench.suite import AdversarialTestSuite

    gen = AdversarialBenchGenerator(seed=42)
    cases = [
        gen.generate_for_proofs()[0],
        gen.generate_for_watermark()[0],
        gen.generate_for_coverage()[0],
        gen.generate_for_synthesis()[0],
        gen.generate_for_leakage()[0],
    ]
    suite = AdversarialTestSuite()
    records = [suite.run_test(case) for case in cases]

    assert {r["target_system"] for r in records} == {
        "proof", "watermark", "coverage", "synthesis", "leakage",
    }
    for record in records:
        assert record["actual_result"] != "executed"
        assert record["evidence_model"] == "real-target-execution-v1"
        evidence = record["target_evidence"]
        assert evidence.get("entrypoint"), record
        assert evidence["entrypoint"] != "input-validation"
        assert evidence.get("timeout_seconds") == 10.0

    watermark = records[1]["target_evidence"]
    assert watermark["correct_verify"] is True
    assert watermark["wrong_message_accepted"] is False
    coverage = records[2]["target_evidence"]
    assert coverage["scan_mismatches"] == []
    assert coverage["coverage_without_positive_evidence"] is False
    leakage = records[4]["target_evidence"]
    assert leakage["exact_control"]["overall_sli"] >= 99.0
