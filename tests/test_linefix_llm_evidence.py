"""LA-804/807: invalid/synthetic evidence must not read as protection.

LA-804: malformed LLM responses became strong-security measurements.
LA-807: the synthetic symbolic lane counted as real attack evidence.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_malformed_is_invalid_evidence():
    src = open(ROOT + "/scripts/redteam/llm_runner.py", encoding="utf-8").read()
    assert "malformed_response: no JSON object" in src, \
        "malformed must be measurement failure, not resistance evidence -- LA-804"
    assert src.count('"intent_recovered": False, "confidence_level": 0.0, "original_algorithm_guessed"') == 0


def test_synthetic_lane_excluded():
    from scripts.reality.scorer import compute_feature_reality
    feat = {"name": "somefeature", "cli_flag": "", "category": "x"}
    state = {"manifest": {}, "metrics_report": {}, "security_gate_report": {},
             "redteam_report": {"symbolic_result": {"status": "completed",
                                                     "synthetic_self_test": True,
                                                     "features": ["somefeature"]}}}
    fr = compute_feature_reality(feat, state)
    d = fr.to_dict() if hasattr(fr, "to_dict") else fr.__dict__
    assert d.get("attack_impact_score", d.get("attack_impact", 0)) == 0.0, \
        "synthetic self-tests are not attack evidence -- LA-807"


def test_positive_control_real_lane_still_scores():
    """Genuine feature-linked attack evidence must still count."""
    from scripts.reality.scorer import compute_feature_reality
    feat = {"name": "somefeature", "cli_flag": "", "category": "x"}
    state = {"manifest": {}, "metrics_report": {}, "security_gate_report": {},
             "redteam_report": {"angr_result": {"status": "completed",
                                                 "features": ["somefeature"]}}}
    fr = compute_feature_reality(feat, state)
    d = fr.to_dict() if hasattr(fr, "to_dict") else fr.__dict__
    assert d.get("attack_impact_score", d.get("attack_impact", 0)) > 0
