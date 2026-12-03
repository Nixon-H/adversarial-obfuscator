"""
test_runtime_truth.py

Tests for Runtime Truth Monitoring (Feature 193).

Test coverage:
- Positive tests verify intended execution parsing, actual evidence collection, gap analysis
- Negative tests verify empty scripts dir, missing build.py, no phases dir
"""
from __future__ import annotations

import os
import sys


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.runtime_truth.monitor import (
    ActualEvidence,
    GapAnalysis,
    IntendedExecution,
    RuntimeTruthMonitor,
)


class TestIntendedExecution:
    """
    TestIntendedExecution
    
    Positive test cases for intendedexecution.
    """
    def test_dataclass(self):
        ie = IntendedExecution(
            stage_name="stage_test", line_number=42,
            call_expression="stage_test(opts)", enabled_by_flag="test-flag",
        )
        assert ie.stage_name == "stage_test"
        assert ie.line_number == 42


class TestActualEvidence:
    """
    TestActualEvidence
    
    Positive test cases for actualevidence.
    """
    def test_dataclass(self):
        ae = ActualEvidence(
            stage_name="stage_test", file_path="/a.py",
            has_assertions=True, has_validations=True,
            assertion_count=5, validation_keywords=["assert"],
            function_defs=["run"],
        )
        assert ae.stage_name == "stage_test"
        assert ae.assertion_count == 5


class TestGapAnalysis:
    """
    TestGapAnalysis
    
    Positive test cases for gapanalysis.
    """
    def test_dataclass(self):
        ga = GapAnalysis(
            stage_name="stage_test", intended=True,
            has_evidence=False, gap_type="missing",
            description="test gap",
        )
        assert ga.stage_name == "stage_test"
        assert ga.gap_type == "missing"


class TestRuntimeTruthMonitorPositive:
    """
    TestRuntimeTruthMonitorPositive
    
    Positive test cases for runtimetruthmonitorpositive.
    """
    def test_parse_multiple_phases(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        assert "intended_execution" in result
        assert "actual_evidence" in result
        assert "gaps" in result
        assert "truth_score" in result

    def test_truth_score_range(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        assert 0.0 <= result["truth_score"] <= 100.0

    def test_actual_evidence_non_empty(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        assert len(result["intended_execution"]) > 0

    def test_evidence_contains_phase_names(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        for ev in result["actual_evidence"]:
            assert "stage_name" in ev
            assert "file_path" in ev
            assert "has_assertions" in ev

    def test_intended_contains_phase_names(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        for intent in result["intended_execution"]:
            assert "stage_name" in intent
            assert "line_number" in intent

    def test_gaps_listed(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        assert isinstance(result["gaps"], list)

    def test_build_flag_detection(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir, exist_ok=True)
        with open(os.path.join(stages_dir, "stage_x.py"), "w") as f:
            f.write("def stage_x(opts):\n    assert opts\n")
        with open(os.path.join(tmpdir, "build.py"), "w") as f:
            f.write(
                'parser.add_argument("--enable-x")\n'
                "def main():\n"
                "    stage_x(opts)\n"
            )
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        # Corrected contract: the call is a BARE unconditional statement —
        # nothing gates it, so enabled_by_flag is honestly None. The old
        # assertion pinned the proximity heuristic, which correlated calls
        # with distant parser.add_argument lines and reported noise.
        assert result["intended_execution"][0]["enabled_by_flag"] is None

    def test_guarded_call_detects_controlling_flag(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir, exist_ok=True)
        with open(os.path.join(stages_dir, "stage_x.py"), "w") as f:
            f.write("def stage_x(opts):\n    assert opts\n")
        with open(os.path.join(tmpdir, "build.py"), "w") as f:
            f.write(
                'parser.add_argument("--enable-x")\n'
                "def main():\n"
                "    if opts.enable_x:\n"
                "        stage_x(opts)\n"
            )
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        flagged = [i for i in result["intended_execution"] if i["stage_name"] == "stage_x"]
        assert flagged, "guarded stage_x call not detected"
        assert flagged[0]["enabled_by_flag"] == "enable_x"

    def test_nested_if_test_call_uses_outer_guard(self, tmpdir):
        # Real build.py shape: `if opts.security_gates:` wrapping
        # `if not stage_security_gates(opts): sys.exit(1)`. The inner If's
        # test CONTAINS the call — it does not control it; the controlling
        # guard is the outer one.
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir, exist_ok=True)
        with open(os.path.join(stages_dir, "stage_g.py"), "w") as f:
            f.write("def stage_g(opts):\n    return True\n")
        with open(os.path.join(tmpdir, "build.py"), "w") as f:
            f.write(
                "def main():\n"
                "    if opts.enable_g:\n"
                "        if not stage_g(opts):\n"
                "            sys.exit(1)\n"
            )
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        flagged = [i for i in result["intended_execution"] if i["stage_name"] == "stage_g"]
        assert flagged, "nested stage_g call not detected"
        assert flagged[0]["enabled_by_flag"] == "enable_g"

    def test_assertion_counting(self):
        monitor = RuntimeTruthMonitor(
            scripts_dir=os.path.join(os.path.dirname(__file__), "..", "scripts")
        )
        result = monitor.record_runtime_truth()
        for ev in result["actual_evidence"]:
            assert isinstance(ev["assertion_count"], int)
            assert ev["assertion_count"] >= 0


class TestRuntimeTruthMonitorNegative:
    """
    TestRuntimeTruthMonitorNegative
    
    Negative test cases — exercises error handling and edge cases for runtimetruthmonitornegative.
    """
    def test_empty_scripts_dir(self, tmpdir):
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        assert result["truth_score"] == 0.0
        assert result["intended_execution"] == []
        assert result["actual_evidence"] == []

    def test_no_build_py(self, tmpdir):
        os.makedirs(os.path.join(tmpdir, "phases"), exist_ok=True)
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        assert result["intended_execution"] == []

    def test_no_stages_dir(self, tmpdir):
        build_py = os.path.join(tmpdir, "build.py")
        with open(build_py, "w") as f:
            f.write("# empty build\n")
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        assert result["actual_evidence"] == []

    def test_build_py_syntax_error(self, tmpdir):
        build_py = os.path.join(tmpdir, "build.py")
        with open(build_py, "w") as f:
            f.write("this is not python {{{")
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        assert result["intended_execution"] == []

    def test_gap_for_missing_phase_file(self, tmpdir):
        build_py = os.path.join(tmpdir, "build.py")
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir, exist_ok=True)
        with open(build_py, "w") as f:
            f.write(
                "import sys\n"
                "from scripts.stages import (\n"
                "    stage_missing_test,\n"
                ")\n"
                "def main():\n"
                "    stage_missing_test(opts)\n"
            )
        stage_file = os.path.join(stages_dir, "stage_missing_test.py")
        if os.path.exists(stage_file):
            os.remove(stage_file)
        monitor = RuntimeTruthMonitor(scripts_dir=str(tmpdir))
        result = monitor.record_runtime_truth()
        gaps = [g for g in result["gaps"] if "missing_phase_file" in g.get("gap_type", "")]
        assert gaps
        assert gaps[0]["stage_name"] == "stage_missing_test"


class TestPhaseIntegration:
    """
    TestPhaseIntegration
    
    Positive test cases for phaseintegration.
    """
    def test_phase_module_importable(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "stage_runtime_truth",
            "scripts/stages/stage_runtime_truth.py",
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert hasattr(mod, "stage_runtime_truth")
        assert callable(mod.stage_runtime_truth)
