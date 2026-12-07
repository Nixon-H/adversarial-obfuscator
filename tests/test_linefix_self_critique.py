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



def test_la885_real_claim_analysis_wired():
    src = open("scripts/self_critique/engine.py").read()
    assert "ClaimDetector" in src
    assert "check_evidence" in src
    assert "evidence channels" in src
    # the dead markdown scan is gone
    # the dead markdown-file scan is fully superseded
    q6_region = src.split("LA-885")[1][:2600]
    assert "claim_validation.md" not in q6_region
    assert "detector.scan_all()" in src


def test_la886_honesty_is_evidence_claim_alignment():
    from scripts.self_critique.engine import SelfCritiqueEngine, CritiqueFinding
    eng = SelfCritiqueEngine()
    eng.last_claim_alignment = {
        "total_claims": 10, "unsupported_claims": 3, "supported_claims": 7}
    eng.findings = [CritiqueFinding(question="q", answer="a",
                                    severity="high", references=[])]
    assert eng.honesty_score() == 0.7


def test_la886_weakness_discovery_does_not_lower_honesty():
    from scripts.self_critique.engine import SelfCritiqueEngine, CritiqueFinding
    eng = SelfCritiqueEngine()
    eng.last_claim_alignment = {
        "total_claims": 10, "unsupported_claims": 3, "supported_claims": 7}
    eng.findings = []
    h_before = eng.honesty_score()
    eng.findings.append(CritiqueFinding(
        question="injected", answer="severe weakness", severity="critical",
        references=[]))
    assert eng.honesty_score() == h_before


def test_la886_pipeline_risk_separate_and_honest():
    from scripts.self_critique.engine import SelfCritiqueEngine, CritiqueFinding
    eng = SelfCritiqueEngine()
    eng.findings = [CritiqueFinding(question="q", answer="a",
                                    severity="critical", references=[])]
    assert eng.pipeline_risk_score() == 1.0
    eng.findings = [CritiqueFinding(question="q", answer="a",
                                    severity="low", references=[])]
    assert eng.pipeline_risk_score() == 0.25


def test_la886_unknown_alignment_fails_closed():
    from scripts.self_critique.engine import SelfCritiqueEngine
    eng = SelfCritiqueEngine()
    eng.findings = []
    assert eng.honesty_score() == 0.0
