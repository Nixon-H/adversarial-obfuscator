"""LA-529: retirement effectiveness assigned from feature-name keywords.

Effectiveness tiers came from substring matches in the feature NAME --
'encrypt' or 'key' in a name meant 'effective' with zero protection
evidence, feeding retirement decisions about what to REMOVE.  Now
honestly unmeasured; the score reflects integration completeness only.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_keyword_effectiveness_tiers():
    from scripts.feature_retirement.analyzer import RetirementAnalyzer
    a = RetirementAnalyzer()
    for name in ("encryption_master", "key_rolling", "poly_engine"):
        assert a.classify_feature_type(name) == "unmeasured", \
            "%s: keyword-derived effectiveness tier is back" % name


def test_bare_name_zero_score():
    from scripts.feature_retirement.analyzer import RetirementAnalyzer
    a = RetirementAnalyzer()
    assert a.compute_effectiveness("encrypt_everything", {}) == 0.0, \
        "a name alone must not fabricate effectiveness"


def test_integration_evidence_positive_control():
    """No feature removal: real integration links still score."""
    from scripts.feature_retirement.analyzer import RetirementAnalyzer
    a = RetirementAnalyzer()
    wired = a.compute_effectiveness("anything", {
        "cli_flag": True, "stage_name": "s", "impl_module": "m",
        "runtime_file": "r", "test_file": "t"})
    assert wired > 0.0


def test_keyword_sets_not_used_for_classification():
    src = open(ROOT + "/scripts/feature_retirement/analyzer.py",
               encoding="utf-8").read()
    i = src.index("def classify_feature_type")
    body = src[i:i+900]
    assert "_HIGH_EFFECTIVENESS" not in body, \
        "classification must not consult name-keyword tiers"
