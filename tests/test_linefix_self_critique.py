"""LA-883 regression pins: assumption evidence inspection honesty."""
import sys

sys.path.insert(0, ".")
from scripts.self_critique.engine import SelfCritiqueEngine


def test_la883_evidence_inspection_performed():
    f = SelfCritiqueEngine(".").question1_assumptions_without_evidence()
    assert "Evidence inspection" in f.answer
    assert "test-file coverage" in f.answer
    assert "validator/verify/check" in f.answer


def test_la883_no_hardcoded_negative():
    f = SelfCritiqueEngine(".").question1_assumptions_without_evidence()
    assert "NONE have evidence" not in f.answer
    assert "all lack verification" not in f.answer


def test_la883_heuristic_boundary_declared():
    f = SelfCritiqueEngine(".").question1_assumptions_without_evidence()
    assert "not visible" in f.answer



def test_la884_ast_metric_classification():
    from scripts.self_critique.engine import SelfCritiqueEngine
    f = SelfCritiqueEngine(".").question3_least_trustworthy_metrics()
    assert "AST return-shape heuristic" in f.answer
    assert "does not establish computational correctness" in f.answer


def test_la884_no_regex_string_matching():
    src = open("scripts/self_critique/engine.py").read()
    assert "ast.parse(content)" in src
    assert "const_rets" in src



def test_la884_q4_assert_bearing_verification():
    src = open("scripts/self_critique/engine.py").read()
    assert "assert-bearing" in src or "ast.Assert" in src
    assert "has_verification += 1" in src


def test_la884_q5_ast_test_counting():
    src = open("scripts/self_critique/engine.py").read()
    assert 'node.name.startswith("test_")' in src
    assert "test functions/classes" in src
