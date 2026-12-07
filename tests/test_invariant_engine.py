"""
test_invariant_engine.py

Tests for Security Invariant Engine (Feature 191).

Test coverage:
- Positive tests verify all five invariants: unreachable features, tautological proofs,
  hardcoded metrics, silent fallbacks, undocumented assumptions
- Negative tests verify nonexistent files, empty source, score ranges
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


from scripts.invariant_engine.engine import (
    InvariantViolation,
    InvariantResult,
    InvariantReport,
    SecurityInvariantEngine,
)


class TestInvariantViolation:
    """
    TestInvariantViolation
    
    Positive test cases for invariantviolation.
    """
    def test_defaults(self):
        v = InvariantViolation(
            invariant_name="test",
            severity="HIGH",
            file_path="a.py",
            line_number=10,
            description="desc",
            code_snippet="code",
        )
        assert v.invariant_name == "test"
        assert v.severity == "HIGH"


class TestInvariantResult:
    """
    TestInvariantResult
    
    Positive test cases for invariantresult.
    """
    def test_defaults(self):
        r = InvariantResult(invariant_name="no_hardcoded_metrics", passed=False)
        assert r.passed is False
        assert r.violations == []
        assert r.checks_performed == 0

    def test_with_violations(self):
        r = InvariantResult(
            invariant_name="test",
            passed=True,
            violations=[
                InvariantViolation("test", "LOW", "b.py", 5, "desc", "code")
            ],
            checks_performed=10,
        )
        assert r.passed is True
        assert len(r.violations) == 1


class TestInvariantReport:
    """
    TestInvariantReport
    
    Positive test cases for invariantreport.
    """
    def test_defaults(self):
        r = InvariantReport()
        assert r.invariant_results == {}
        assert r.violations_found == 0
        assert r.invariant_score == 100.0

    def test_with_data(self):
        r = InvariantReport(
            invariant_results={
                "test": InvariantResult("test", passed=True),
            },
            violations_found=0,
            invariant_score=95.0,
        )
        assert r.invariant_score == 95.0


class TestSecurityInvariantEngine:
    """
    TestSecurityInvariantEngine
    
    Positive test cases for securityinvariantengine.
    """
    def test_init(self):
        e = SecurityInvariantEngine()
        assert e.root_dir is not None
        assert os.path.isdir(e.root_dir)

    def test_find_py_files(self):
        e = SecurityInvariantEngine()
        files = e._find_py_files()
        assert len(files) > 0
        for f in files:
            assert f.endswith(".py")

    def test_read_source(self, tmp_path):
        e = SecurityInvariantEngine()
        tmp_file = tmp_path / "_test_source.py"
        tmp_file.write_text("x = 1\n", encoding="utf-8")
        source = e._read_source(str(tmp_file))
        assert source == "x = 1\n"

    def test_read_source_nonexistent(self):
        e = SecurityInvariantEngine()
        source = e._read_source("/tmp/nonexistent_file.py")
        assert source == ""

    def test_read_lines(self, tmp_path):
        e = SecurityInvariantEngine()
        tmp_file = tmp_path / "_test_lines.py"
        tmp_file.write_text("a\nb\nc\n", encoding="utf-8")
        lines = e._read_lines(str(tmp_file))
        assert len(lines) == 3

    def test_read_lines_nonexistent(self):
        e = SecurityInvariantEngine()
        lines = e._read_lines("/tmp/nonexistent.py")
        assert lines == []

    def test_check_no_feature_unreachable(self):
        e = SecurityInvariantEngine()
        result = e._check_no_feature_unreachable()
        assert isinstance(result, InvariantResult)
        assert result.invariant_name == "no_feature_unreachable"

    def test_check_no_tautological_proof(self):
        e = SecurityInvariantEngine()
        result = e._check_no_tautological_proof()
        assert isinstance(result, InvariantResult)
        assert result.invariant_name == "no_tautological_proof"

    def test_check_no_hardcoded_metrics(self):
        e = SecurityInvariantEngine()
        result = e._check_no_hardcoded_metrics()
        assert isinstance(result, InvariantResult)
        assert result.invariant_name == "no_hardcoded_metrics"

    def test_check_no_silent_fallback(self, tmp_path):
        (tmp_path / "silent.py").write_text(
            "def f():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception:\n"
            "        pass\n",
            encoding="utf-8",
        )
        e = SecurityInvariantEngine(root_dir=str(tmp_path))
        result = e._check_no_silent_fallback()
        assert isinstance(result, InvariantResult)
        assert result.invariant_name == "no_silent_fallback"
        assert result.passed is False
        assert len(result.violations) == 1
        assert result.violations[0].file_path == "silent.py"

    def test_check_no_silent_fallback_reported_handler_passes(self, tmp_path):
        (tmp_path / "reported.py").write_text(
            "def f():\n"
            "    try:\n"
            "        return 1\n"
            "    except Exception as exc:\n"
            "        print(exc)\n",
            encoding="utf-8",
        )
        e = SecurityInvariantEngine(root_dir=str(tmp_path))
        result = e._check_no_silent_fallback()
        assert result.passed is True
        assert result.violations == []

    def test_invariant_file_walk_excludes_generated_evidence_trees(self, tmp_path):
        (tmp_path / "re-bench").mkdir()
        (tmp_path / "audit").mkdir()
        (tmp_path / "src").mkdir()
        (tmp_path / "re-bench" / "generated.py").write_text("x=1\n")
        (tmp_path / "audit" / "generated.py").write_text("x=1\n")
        (tmp_path / "src" / "real.py").write_text("x=1\n")
        e = SecurityInvariantEngine(root_dir=str(tmp_path))
        files = e._find_py_files()
        assert str(tmp_path / "src" / "real.py") in files
        assert not any("re-bench" in path or "audit" in path for path in files)

    def test_check_no_undocumented_assumptions(self):
        e = SecurityInvariantEngine()
        result = e._check_no_undocumented_assumptions()
        assert isinstance(result, InvariantResult)
        assert result.invariant_name == "no_undocumented_assumptions"

    def test_verify_invariants_returns_dict(self):
        e = SecurityInvariantEngine()
        result = e.verify_invariants()
        assert isinstance(result, dict)
        assert "invariant_results" in result
        assert "violations_found" in result
        assert "invariant_score" in result

    def test_all_invariants_present(self):
        e = SecurityInvariantEngine()
        result = e.verify_invariants()
        names = [
            "no_feature_unreachable",
            "no_tautological_proof",
            "no_hardcoded_metrics",
            "no_silent_fallback",
            "no_undocumented_assumptions",
        ]
        for name in names:
            assert name in result["invariant_results"]

    def test_invariant_score_in_range(self):
        e = SecurityInvariantEngine()
        result = e.verify_invariants()
        assert 0 <= result["invariant_score"] <= 100

    def test_each_invariant_has_violations_list(self):
        e = SecurityInvariantEngine()
        result = e.verify_invariants()
        for inv_result in result["invariant_results"].values():
            assert "violations" in inv_result
            assert "passed" in inv_result
            assert "checks_performed" in inv_result


class TestInvariantEngineIntegration:
    """
    TestInvariantEngineIntegration
    
    Positive test cases for invariantengineintegration.
    """
    def test_full_verification(self):
        e = SecurityInvariantEngine()
        result = e.verify_invariants()
        assert len(result["invariant_results"]) == 5
        total_violations = sum(
            len(r["violations"]) for r in result["invariant_results"].values()
        )
        assert result["violations_found"] == total_violations


def test_la1435_feature_reachability_controlled_positive_and_negative(tmp_path):
    scripts = tmp_path / "scripts"
    stages = scripts / "stages"
    stages.mkdir(parents=True)
    (scripts / "build.py").write_text("def main():\n    stage_reachable()\n")
    (stages / "__init__.py").write_text(
        "from .stage01_a import stage_reachable, stage_orphan\n")
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    result = engine._check_no_feature_unreachable()
    assert result.passed is False
    assert [v.description for v in result.violations] == [
        "Stage function 'stage_orphan' is NOT called from build.py"]

    (stages / "__init__.py").write_text(
        "from .stage01_a import stage_reachable\n")
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    result = engine._check_no_feature_unreachable()
    assert result.passed is True
    assert result.violations == []
    assert result.checks_performed == 1


def test_la1435_tautological_proof_controlled_both_directions(tmp_path):
    (tmp_path / "proofs.py").write_text(
        "def verify_always(input_proof):\n"
        "    return True\n"
        "def verify_actual(input_proof):\n"
        "    return bool(input_proof)\n",
        encoding="utf-8",
    )
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    result = engine._check_no_tautological_proof()
    assert result.passed is False
    assert len(result.violations) == 1
    assert "verify_always" in result.violations[0].code_snippet or \
        "verify_always" in result.violations[0].description


def test_la1435_hardcoded_metric_controlled_both_directions(tmp_path):
    (tmp_path / "metrics.py").write_text(
        "def measured(events):\n"
        "    fabricated = {'security_score': 0.95}\n"
        "    computed = {'security_score': len(events) / 10.0}\n"
        "    return fabricated, computed\n",
        encoding="utf-8",
    )
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    result = engine._check_no_hardcoded_metrics()
    assert result.passed is False
    assert len(result.violations) == 1
    assert "0.95" in result.violations[0].description


def test_la1435_undocumented_public_api_controlled_both_directions(tmp_path):
    (tmp_path / "docs.py").write_text(
        "def undocumented_public(x):\n"
        "    return x\n"
        "def documented_public(x):\n"
        "    '''Documents behavior and boundary conditions.'''\n"
        "    return x\n"
        "def _private_helper(x):\n"
        "    return x\n",
        encoding="utf-8",
    )
    engine = SecurityInvariantEngine(root_dir=str(tmp_path))
    result = engine._check_no_undocumented_assumptions()
    assert result.passed is False
    assert len(result.violations) == 1
    assert "undocumented_public" in result.violations[0].description
