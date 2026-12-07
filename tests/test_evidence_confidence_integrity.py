"""
test_evidence_confidence_integrity.py

Regression tests for evidence-confidence integrity bugs found in the
meta-assurance layer (scripts/self_check, scripts/security_regression,
scripts/coverage, scripts/independent_review, scripts/runtime_truth,
scripts/false_confidence, scripts/claim_verifier, scripts/reality).

Each test pins a concrete corruption mode: fabricated passing metrics,
vacuous scans reporting clean results, misattributed evidence, and
audit evidence destroyed or inverted before reporting.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ---------------------------------------------------------------------------
# security_regression: missing reports must not be fabricated into passes
# ---------------------------------------------------------------------------

class TestMetricsCollectorNoFabrication:
    def test_missing_reports_zero_filled_not_fabricated_passing_scores(self, tmp_path):
        """Unmeasured metrics in an empty build dir must be 0.0, never a
        fabricated passing value like 0.75 (which equalled the default
        baseline and passed every regression gate)."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_all_metrics()
        required = (
            "cfg_entropy", "ai_resistance", "proof_coverage",
            "survivability", "plaintext_exposure", "semantic_leakage",
            "watermark_survival", "symbolic_resistance",
        )
        for key in required:
            assert key in metrics, f"key {key} must remain present (total function)"
            assert metrics[key] == 0.0, f"unmeasured {key} must be an honest zero, got {metrics[key]}"

    def test_empty_build_fails_all_regression_gates(self, tmp_path):
        """A build with no security reports at all must fail every gate,
        not pass 8/8 as it did when missing metrics were fabricated."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        from scripts.security_regression.checker import RegressionChecker
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_all_metrics()
        checker = RegressionChecker(baseline_path=str(tmp_path / "no_baseline.json"))
        results = checker.check_all_gates(metrics)
        assert results, "gates must be evaluated"
        assert not any(r.passed for r in results), (
            "no gate may pass when every metric is unmeasured"
        )

    def test_strict_collection_returns_honest_zeros_without_crashing(self, tmp_path):
        """collect_with_fallback must not fabricate passing scores for
        unmeasured metrics, and must not crash the pipeline either: honest
        zeros flow into visible gate failures (crashing would prevent the
        gate report from being written at all)."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_with_fallback()  # must not raise
        assert all(v == 0.0 for v in metrics.values()), (
            "unmeasured metrics must be honest zeros, not fabricated passes"
        )
        assert len(collector._fabricated) == 8

    def test_unmeasured_metrics_produce_visible_gate_failures(self, tmp_path):
        """End-to-end: the pipeline path (collect_with_fallback -> gates)
        must produce failing BLOCKER results, not passes and not a crash."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        from scripts.security_regression.checker import RegressionChecker
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_with_fallback()
        checker = RegressionChecker(baseline_path=str(tmp_path / "no_baseline.json"))
        results = checker.check_all_gates(metrics)
        assert checker.has_blockers(results), (
            "missing security reports must produce BLOCKER gate failures"
        )

    def test_measured_metrics_are_not_marked_missing(self, tmp_path):
        """A metric backed by a real report file is measured, not fabricated:
        the strict path must not raise for it.

        LA-1563: measurement requires structural evidence, not a bare
        number -- the report must carry the per-stage breakdown a real
        scan produces, consistent with the overall claim."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        proof_dir = tmp_path / "proof_coverage"
        proof_dir.mkdir()
        (proof_dir / "proof_coverage_report.json").write_text(
            json.dumps({
                "overall_coverage": 95.0,
                "stage_scores": {
                    "ast_ir": {"coverage_percent": 95.0, "has_proof": True},
                    "ir_llvm": {"coverage_percent": 95.0, "has_proof": True},
                },
                "uncovered_stages": [],
                "generated_at": "2026-12-05T00:00:00+00:00",
            })
        )
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_all_metrics()
        assert metrics["proof_coverage"] == pytest.approx(0.95)
        assert "proof_coverage" not in collector._fabricated
        assert "cfg_entropy" in collector._fabricated

    def test_bare_number_report_is_not_accepted_as_measured(self, tmp_path):
        """LA-1563: a hand-written overall figure without per-stage
        evidence is indistinguishable from fabrication and must not
        count as measured."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        proof_dir = tmp_path / "proof_coverage"
        proof_dir.mkdir()
        (proof_dir / "proof_coverage_report.json").write_text(
            json.dumps({"overall_coverage": 95.0})
        )
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_all_metrics()
        assert metrics["proof_coverage"] == pytest.approx(0.0), \
            "bare unverified number trusted as measurement"
        assert "proof_coverage" in collector._fabricated

    def test_internally_contradictory_report_is_not_accepted(self, tmp_path):
        """LA-1563: a report whose stage evidence contradicts its overall
        claim (uncovered stage scored high) is planted or corrupt."""
        from scripts.security_regression.metrics_collector import MetricsCollector
        proof_dir = tmp_path / "proof_coverage"
        proof_dir.mkdir()
        (proof_dir / "proof_coverage_report.json").write_text(
            json.dumps({
                "overall_coverage": 95.0,
                "stage_scores": {
                    "ast_ir": {"coverage_percent": 96.0, "has_proof": True},
                },
                "uncovered_stages": ["ast_ir"],
            })
        )
        collector = MetricsCollector(build_dir=str(tmp_path))
        metrics = collector.collect_all_metrics()
        assert metrics["proof_coverage"] == pytest.approx(0.0), \
            "internally contradictory evidence trusted as measurement"


# ---------------------------------------------------------------------------
# self_check: repository root must resolve correctly
# ---------------------------------------------------------------------------

class TestSelfCheckRootResolution:
    def test_root_points_at_repo_root_not_scripts_dir(self):
        """_ROOT must be the repository root; two dirnames from
        scripts/self_check/checker.py only reach scripts/."""
        from scripts.self_check import checker as self_audit_module
        assert os.path.isdir(os.path.join(self_audit_module._ROOT, "tests"))
        assert os.path.isdir(os.path.join(self_audit_module._ROOT, "scripts"))

    def test_check_tests_does_not_report_missing_tests_directory(self):
        """The tests/ directory exists in this repo; the audit must not
        emit the spurious critical 'Tests directory missing' finding that
        the broken _ROOT produced on every run."""
        from scripts.self_check.checker import SelfChecker
        reviewer = SelfChecker(build_dir="/nonexistent-build")
        cat = reviewer.scan_tests()
        titles = [f.title for f in cat.findings]
        assert "Tests directory missing" not in titles
        assert cat.score > 0.0

    def test_check_debt_actually_scans_scripts_tree(self):
        """With the broken _ROOT the debt scan walked scripts/scripts
        (nonexistent) and reported a vacuous perfect 100 with zero findings.
        The real scripts/ tree contains debt markers, so the scan must
        either produce findings or a score reflecting real content."""
        from scripts.self_check.checker import SelfChecker
        reviewer = SelfChecker(build_dir="/nonexistent-build")
        cat = reviewer.check_debt()
        # The real tree has hundreds of NotImplementedError/TODO/pass markers;
        # a perfect score with zero findings is only possible when nothing
        # was scanned.
        assert not (cat.score == 100.0 and len(cat.findings) == 0), (
            "debt audit scanned nothing — vacuous perfect score"
        )


# ---------------------------------------------------------------------------
# independent_review: reachability must follow real wiring
# ---------------------------------------------------------------------------

def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)


class TestIndependentReviewReachability:
    def _make_tree(self, tmp_path, build_py, phases):
        scripts_dir = tmp_path / "scripts"
        _write(str(scripts_dir / "build.py"), build_py)
        for fname, content in phases.items():
            _write(str(scripts_dir / "stages" / fname), content)
        return str(tmp_path)

    def test_numbered_phase_wired_by_module_import_is_reachable(self, tmp_path):
        """stage01_obfuscate.py defines stage_obfuscate(); build.py wires it
        via 'from scripts.stages.stage01_obfuscate import stage_obfuscate'.
        The old name-only matching reported it NOT referenced."""
        from scripts.independent_review.reviewer import IndependentReviewer
        root = self._make_tree(
            tmp_path,
            "from scripts.stages.stage01_obfuscate import stage_obfuscate\n"
            "stage_obfuscate(opts)\n",
            {"stage01_obfuscate.py": "def stage_obfuscate(opts):\n    return True\n"},
        )
        reviewer = IndependentReviewer(root_dir=root)
        findings = reviewer.check_reachability()
        entry = [f for f in findings if f["phase"] == "stage01_obfuscate"]
        assert entry and entry[0]["reachable"] is True

    def test_package_level_function_import_is_reachable(self, tmp_path):
        """build.py commonly does 'from scripts.stages import stage_x' —
        the function-name signal must map back to the defining module."""
        from scripts.independent_review.reviewer import IndependentReviewer
        root = self._make_tree(
            tmp_path,
            "from scripts.stages import stage_widget\nphase_widget(opts)\n",
            {"stage77_widget.py": "def stage_widget(opts):\n    return True\n"},
        )
        reviewer = IndependentReviewer(root_dir=root)
        findings = reviewer.check_reachability()
        entry = [f for f in findings if f["phase"] == "stage77_widget"]
        assert entry and entry[0]["reachable"] is True

    def test_genuinely_unwired_phase_is_still_flagged(self, tmp_path):
        """Detection must not collapse into vacuous reachability: a phase
        that nothing references stays unreachable."""
        from scripts.independent_review.reviewer import IndependentReviewer
        root = self._make_tree(
            tmp_path,
            "from scripts.stages import stage_used\nphase_used(opts)\n",
            {
                "stage01_used.py": "def stage_used(opts):\n    return True\n",
                "stage02_orphan.py": "def stage_orphan(opts):\n    return True\n",
            },
        )
        reviewer = IndependentReviewer(root_dir=root)
        findings = reviewer.check_reachability()
        orphan = [f for f in findings if f["phase"] == "stage02_orphan"]
        used = [f for f in findings if f["phase"] == "stage01_used"]
        assert orphan and orphan[0]["reachable"] is False
        assert used and used[0]["reachable"] is True


# ---------------------------------------------------------------------------
# runtime_truth: default paths and evidence-file mapping
# ---------------------------------------------------------------------------

class TestRuntimeTruthMonitor:
    def test_default_scripts_dir_exists(self):
        """The default scripts_dir previously resolved to the nonexistent
        scripts/scripts, silently emptying every scan."""
        from scripts.runtime_truth.monitor import RuntimeTruthMonitor
        monitor = RuntimeTruthMonitor()
        assert os.path.isdir(monitor.scripts_dir)
        assert os.path.isfile(os.path.join(monitor.scripts_dir, "build.py"))

    def test_numbered_phase_evidence_not_reported_missing(self, tmp_path):
        """stage_widget() lives in stage07_widget.py. Evidence lookup by
        bare filename reported a false missing-file gap; the function->file
        map must find the implementing module.  LA-1444 renamed the gap to
        missing_stage_file and made runtime execution the evidence: the
        implemented-but-never-executed stage must be no_runtime_trace, NOT
        missing_stage_file -- and a genuinely absent implementation must
        still diagnose as missing (the negative control)."""
        from scripts.runtime_truth.monitor import RuntimeTruthMonitor
        scripts_dir = tmp_path / "scripts"
        _write(
            str(scripts_dir / "build.py"),
            "def main():\n    stage_widget(opts)\n    stage_ghost(opts)\n",
        )
        _write(
            str(scripts_dir / "stages" / "stage07_widget.py"),
            "def stage_widget(opts):\n    assert opts is not None\n",
        )
        monitor = RuntimeTruthMonitor(scripts_dir=str(scripts_dir))
        result = monitor.record_runtime_truth()
        gap_map = {g["stage_name"]: g["gap_type"] for g in result["gaps"]}
        assert gap_map.get("stage_widget") != "missing_stage_file", (
            "implemented stage falsely reported as missing its file"
        )
        assert gap_map.get("stage_widget") == "no_runtime_trace", (
            "implemented but never executed: honest absence of runtime evidence"
        )
        assert gap_map.get("stage_ghost") == "missing_stage_file", (
            "negative control: a stage with no implementing module anywhere "
            "must still diagnose as missing"
        )
        ev = [a for a in result["actual_evidence"] if a["stage_name"] == "stage_widget"]
        assert ev, "an evidence entry must exist for the implementing module"
        assert ev[0]["traced"] is False


# ---------------------------------------------------------------------------
# coverage map: tracker skip evidence must survive
# ---------------------------------------------------------------------------

class _FakeBlock:
    instructions: list = []
    terminator = None


class _FakeFunc:
    def __init__(self, name):
        self.name = name
        self.blocks = [_FakeBlock()]


class _FakeModule:
    name = "mod"
    def __init__(self, names):
        self.functions = [_FakeFunc(n) for n in names]


class TestCoverageMapSkipEvidence:
    def _generate(self):
        from scripts.coverage.coverage_map import generate_coverage_map
        from scripts.coverage.pipeline_tracker import PipelineTracker

        class Opts:
            rop = True  # ROP flag enabled globally

        class State:
            opts = Opts()

        tracker = PipelineTracker()
        tracker.record_skip("small_fn", "ROP", "function too small for gadget chain")
        tracker.record_protection("big_fn", "ROP", source="test", evidence={"before": "plain-ir", "after": "protected-ir"})
        State.globals = {"tracker": tracker}
        module = _FakeModule(["small_fn", "big_fn"])
        return generate_coverage_map(module, State())

    def test_tracker_skip_overrides_flag_inference(self):
        """A protection whose CLI flag is on but which the pass explicitly
        skipped for a function must report that function as UNprotected —
        otherwise coverage is a false positive on every skipped function."""
        import logging
        logging.disable(logging.CRITICAL)  # silence evidence_hash warnings for other protections
        try:
            cm = self._generate()
        finally:
            logging.disable(logging.NOTSET)
        assert cm.functions["small_fn"].protections["ROP"] is False
        assert cm.functions["big_fn"].protections["ROP"] is True

    def test_skip_reasons_survive_into_uncovered_paths(self):
        """The skip reason ('function too small...') was wiped by the
        unconditional uncovered_paths reassignment. The audit trail must
        preserve it."""
        import logging
        logging.disable(logging.CRITICAL)
        try:
            cm = self._generate()
        finally:
            logging.disable(logging.NOTSET)
        uncovered = cm.functions["small_fn"].uncovered_paths
        assert any("too small" in u for u in uncovered), (
            f"skip reason lost; uncovered_paths={uncovered}"
        )


# ---------------------------------------------------------------------------
# false_confidence: single-file scans must not be vacuous
# ---------------------------------------------------------------------------

class TestFalseConfidenceSingleFile:
    def test_single_file_scan_detects_patterns(self, tmp_path):
        """os.walk() on a file path yields nothing, so scanning one file
        always reported zero findings — a false clean bill of health."""
        from scripts.false_confidence.detector import FalseConfidenceDetector
        target = tmp_path / "check.py"
        target.write_text("def verify_signature(blob):\n    assert True\n")
        detector = FalseConfidenceDetector(str(target))
        result = detector.scan_all()
        assert result.total_count > 0, "single-file scan must not be vacuous"
        assert any(p.pattern_name == "fake assertion" for p in result.patterns_found)

    def test_check_all_scopes_file_results_to_that_file(self, tmp_path):
        """scan_all() previously scanned the parent directory for file
        inputs, attributing sibling files' findings to the audited file."""
        from scripts.false_confidence.scan import scan_all
        clean = tmp_path / "clean_mod.py"
        dirty = tmp_path / "dirty_mod.py"
        clean.write_text("def add(a, b):\n    return a + b\n")
        dirty.write_text("def verify(blob):\n    assert True\n")
        results = scan_all([str(clean)])
        assert str(clean) in results
        r = results[str(clean)]
        offending = [p for p in r.patterns_found if p.file_match != str(clean)]
        assert not offending, "findings from sibling files leaked into the file audit"
        assert not any(p.pattern_name == "fake assertion" for p in r.patterns_found)


# ---------------------------------------------------------------------------
# claim_verifier: check_file must scope detection to the file
# ---------------------------------------------------------------------------

class TestClaimVerifierFileScope:
    def test_check_file_does_not_import_neighbour_claims(self, tmp_path):
        """check_file() scanned the whole parent directory: claims from
        sibling files contaminated the audit of a clean file."""
        from scripts.claim_verifier.verifier import check_file
        clean = tmp_path / "clean.py"
        dirty = tmp_path / "dirty.py"
        clean.write_text("# plain module\nx = 1\n")
        dirty.write_text("# this product is unbreakable and invulnerable\ny = 2\n")
        result = check_file(str(clean))
        assert result.total_claims == 0, (
            f"claims from sibling files leaked into single-file audit: "
            f"{[m.claim_text for m in result.matches]}"
        )

    def test_check_file_detects_claims_in_the_file_itself(self, tmp_path):
        """Positive control: claims in the audited file are still found."""
        from scripts.claim_verifier.verifier import check_file
        target = tmp_path / "marketing.py"
        target.write_text("# this product is unbreakable\nz = 3\n")
        result = check_file(str(target))
        assert any(m.claim_text == "unbreakable" for m in result.matches)


# ---------------------------------------------------------------------------
# reality scorer: load_from_build must honor its build_dir argument
# ---------------------------------------------------------------------------

class TestRealityLoadFromBuild:
    def test_build_dir_argument_controls_artifact_source(self, tmp_path):
        """load_from_build(build_dir) previously ignored build_dir and read
        the default BUILD_DIR — scoring a different build's artifacts while
        attributing them to the requested one."""
        from scripts.reality.scorer import load_from_build
        empty_dir = tmp_path / "empty_build"
        empty_dir.mkdir()
        rich_dir = tmp_path / "rich_build"
        rich_dir.mkdir()
        (rich_dir / "metrics_report.json").write_text(json.dumps({"overall": 0.99}))
        empty_report = load_from_build(str(empty_dir))
        rich_report = load_from_build(str(rich_dir))
        fr_empty = empty_report.feature_scores["CFG Flattening"]
        fr_rich = rich_report.feature_scores["CFG Flattening"]
        assert fr_empty.attack_impact_score != fr_rich.attack_impact_score, (
            "identical scores for different artifact sets — build_dir ignored"
        )
        assert "metrics_data" in fr_empty.missing_evidence
        assert "metrics_data" not in fr_rich.missing_evidence
