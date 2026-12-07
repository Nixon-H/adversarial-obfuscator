"""
test_verification_diversity.py

Tests for Verification Diversity Analysis (Feature 185).

Test coverage:
- Positive tests verify static, runtime, symbolic, formal, and adversarial verification
- Negative tests verify empty directories, missing __init__.py, graceful handling
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.verification_diversity.diversity import (
    VerificationDiversityAnalyzer,
    analyze_verification_diversity,
)


class TestStaticVerify:
    """
    TestStaticVerify
    
    Positive test cases for staticverify.
    """
    def test_static_verify_returns_list(self):
        analyzer = VerificationDiversityAnalyzer()
        results = analyzer.static_verify()
        assert isinstance(results, list)
        # the real repository always has phases to scan; an empty list is
        # a regression, not a case the old ``if results:`` guard may hide
        assert results, "static_verify returned no records on the real tree"
        assert "module" in results[0]
        assert "status" in results[0]

    def test_static_verify_finds_phases(self):
        analyzer = VerificationDiversityAnalyzer()
        results = analyzer.static_verify()
        exported = [r for r in results if r.get("status") == "exported"]
        assert len(exported) > 0

    def test_static_verify_missing_stages_dir(self, tmpdir):
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = os.path.join(tmpdir, "nonexistent")
        results = analyzer.static_verify()
        assert len(results) == 1
        assert results[0].get("status") in ("missing_init", "cannot_load")


class TestRuntimeVerify:
    """
    TestRuntimeVerify
    
    Positive test cases for runtimeverify.
    """
    def test_runtime_verify_returns_list(self):
        analyzer = VerificationDiversityAnalyzer()
        results = analyzer.runtime_verify()
        assert isinstance(results, list)

    def test_runtime_verify_calls_phases(self):
        analyzer = VerificationDiversityAnalyzer()
        results = analyzer.runtime_verify()
        called = [r for r in results if r.get("status") == "called"]
        assert len(called) > 0


class TestSymbolicVerify:
    """
    TestSymbolicVerify
    
    Positive test cases for symbolicverify.
    """
    def test_symbolic_verify_counts_branches(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir)
        fp = os.path.join(stages_dir, "stage_test.py")
        with open(fp, "w") as f:
            f.write(
                "def stage_test(args):\n"
                "    if args:\n"
                "        return 1\n"
                "    else:\n"
                "        return 0\n"
            )
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = stages_dir
        results = analyzer.symbolic_verify()
        test_entry = [r for r in results if "stage_test" in r.get("module", "")]
        assert len(test_entry) >= 1
        assert test_entry[0]["branches"] >= 1

    def test_symbolic_verify_no_if(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir)
        fp = os.path.join(stages_dir, "stage_flat.py")
        with open(fp, "w") as f:
            f.write("def stage_flat(args):\n    return 42\n")
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = stages_dir
        results = analyzer.symbolic_verify()
        flat = [r for r in results if "stage_flat" in r.get("module", "")]
        assert flat[0]["branches"] == 0

    def test_symbolic_empty_dir(self, tmpdir):
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = tmpdir
        results = analyzer.symbolic_verify()
        assert len(results) == 0


class TestFormalVerify:
    """
    TestFormalVerify
    
    Positive test cases for formalverify.
    """
    def test_formal_verify_detects_assertions(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir)
        fp = os.path.join(stages_dir, "stage_with_assert.py")
        with open(fp, "w") as f:
            f.write("def stage_with_assert(args):\n    assert args is not None\n")
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = stages_dir
        results = analyzer.formal_verify()
        entry = [r for r in results if "stage_with_assert" in r.get("module", "")]
        assert entry[0]["has_assertions"]

    def test_formal_verify_no_assertions(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir)
        fp = os.path.join(stages_dir, "stage_no_assert.py")
        with open(fp, "w") as f:
            f.write("def stage_no_assert(args):\n    return 1\n")
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = stages_dir
        results = analyzer.formal_verify()
        entry = [r for r in results if "stage_no_assert" in r.get("module", "")]
        assert not entry[0]["has_assertions"]


class TestAdversarialVerify:
    """
    TestAdversarialVerify
    
    Positive test cases for adversarialverify.
    """
    def test_adversarial_verify_tests_inputs(self):
        # LA-1014: the pre-fix test asserted >= 4 because the implementation
        # hard-coded a fabricated 5 for every module.  The honest measurement
        # counts real adversarial-test evidence in the test tree; the
        # contract is now integrity of the measurement, not the fabrication.
        analyzer = VerificationDiversityAnalyzer()
        results = analyzer.adversarial_verify()
        assert isinstance(results, list)
        assert results, "adversarial_verify returned no records on the real tree"
        assert all(isinstance(r["adversarial_inputs_tested"], int) for r in results)
        assert all(r["adversarial_inputs_tested"] >= 0 for r in results)
        assert all("measurement_basis" in r for r in results)


class TestDisagreements:
    """
    TestDisagreements
    
    Positive test cases for disagreements.
    """
    def test_disagreement_detected(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir)
        phases_init = os.path.join(stages_dir, "__init__.py")
        with open(phases_init, "w") as f:
            f.write("from .stage_test import stage_test\n")
        fp = os.path.join(stages_dir, "stage_test.py")
        with open(fp, "w") as f:
            f.write(
                "def stage_test(args):\n"
                "    if args:\n"
                "        return 1\n"
                "    else:\n"
                "        return 0\n"
            )
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = stages_dir
        analyzer.results["static"] = [{"module": "stage_test", "status": "exported"}]
        analyzer.results["runtime"] = [{"module": "stage_test", "status": "called"}]
        analyzer.results["symbolic"] = [{"module": "stage_test", "status": "analyzed"}]
        analyzer.results["formal"] = [{"module": "stage_test", "status": "no_assertions"}]
        analyzer.results["adversarial"] = [{"module": "stage_test", "status": "adversarial_tested"}]
        analyzer._find_disagreements()
        assert len(analyzer.disagreements) >= 1


class TestTopLevelFunction:
    """
    TestTopLevelFunction
    
    Positive test cases for toplevelfunction.
    """
    def test_analyze_returns_dict(self):
        result = analyze_verification_diversity()
        assert isinstance(result, dict)
        for key in ("per_strategy_results", "disagreements", "breadth_measurements", "total_modules"):
            assert key in result

    def test_all_five_strategies_present(self):
        result = analyze_verification_diversity()
        strategies = result.get("per_strategy_results", {})
        for expected in ("static", "runtime", "symbolic", "formal", "adversarial"):
            assert expected in strategies


class TestNegativeCases:
    """
    TestNegativeCases
    
    Negative test cases — exercises error handling and edge cases for negativecases.
    """
    def test_empty_stages_dir_returns_empty_results(self, tmpdir):
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = tmpdir
        results = analyzer.run_all()
        total = sum(len(v) for v in results["per_strategy_results"].values())
        # the honest empty-tree result: one static record reporting the
        # missing package, nothing else -- never a vacuous tautology
        assert total == 1
        assert results["per_strategy_results"]["static"][0]["status"] == "missing_init"

    def test_no_phases_init_graceful(self, tmpdir):
        stages_dir = os.path.join(tmpdir, "phases")
        os.makedirs(stages_dir)
        fp = os.path.join(stages_dir, "stage_orphan.py")
        with open(fp, "w") as f:
            f.write("def stage_orphan(args):\n    return 1\n")
        analyzer = VerificationDiversityAnalyzer()
        analyzer.stages_dir = stages_dir
        static = analyzer.static_verify()
        assert len(static) >= 1
        assert static[0].get("status") in ("missing_init", "cannot_load")


def test_la1423_symbolic_result_is_control_flow_analysis_not_if_count(tmp_path):
    """A loop and exceptional branch must change the honest path analysis."""
    (tmp_path / "stage_controlled.py").write_text(
        "def stage_controlled(args):\n"
        "    total = 0\n"
        "    while args:\n"
        "        try:\n"
        "            total += 1 if args and len(args) > 1 else 2\n"
        "        except ValueError:\n"
        "            total -= 1\n"
        "        args = args[1:]\n"
        "    return total\n",
        encoding="utf-8",
    )
    analyzer = VerificationDiversityAnalyzer()
    analyzer.stages_dir = str(tmp_path)
    entry = analyzer.symbolic_verify()[0]
    assert entry["decision_breakdown"]["if_branches"] == 1
    assert entry["decision_breakdown"]["bool_shortcircuits"] >= 1
    assert entry["decision_breakdown"]["exception_handlers"] == 1
    assert entry["decision_breakdown"]["for_while_loops"] == 1
    assert entry["paths_input_dependent"] is True
    assert "zero_one_iteration" in entry["measurement_basis"]


def test_la1423_formal_strategy_is_not_mislabeled_as_formal_verification(tmp_path):
    (tmp_path / "stage_asserting.py").write_text(
        "def stage_asserting(args):\n    assert args is not None\n",
        encoding="utf-8",
    )
    analyzer = VerificationDiversityAnalyzer()
    analyzer.stages_dir = str(tmp_path)
    entry = analyzer.formal_verify()[0]
    assert entry["has_assertions"] is True
    assert entry["is_formal_verification"] is False
    assert "NOT formal verification" in entry["measurement_semantics"]


def test_la1423_adversarial_counts_come_from_controlled_evidence(tmp_path, monkeypatch):
    (tmp_path / "__init__.py").write_text(
        "from .stage_hit import stage_hit\nfrom .stage_miss import stage_miss\n",
        encoding="utf-8",
    )
    (tmp_path / "stage_hit.py").write_text("def stage_hit(args):\n    return 1\n")
    (tmp_path / "stage_miss.py").write_text("def stage_miss(args):\n    return 2\n")
    analyzer = VerificationDiversityAnalyzer()
    analyzer.stages_dir = str(tmp_path)
    monkeypatch.setattr(analyzer, "_scan_adversarial_test_evidence",
                        lambda: {"stage_hit": 2, "stage_miss": 0})
    rows = {row["module"]: row for row in analyzer.adversarial_verify()}
    assert rows["stage_hit.py"]["adversarial_inputs_tested"] == 2
    assert rows["stage_hit.py"]["status"] == "adversarial_tested"
    assert rows["stage_miss.py"]["adversarial_inputs_tested"] == 0
    assert rows["stage_miss.py"]["status"] == "not_adversarially_tested"
