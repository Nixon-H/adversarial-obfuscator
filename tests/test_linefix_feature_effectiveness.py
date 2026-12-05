"""LA-525/LA-526: feature effectiveness scorer defects.

LA-525: default scripts_dir was <repo>/scripts/scripts -- the scorer
raised FileNotFoundError before scoring anything.  LA-526: scoring was
keyword-presence (the bare word "score" earned full impact credit);
now measurement shapes are required and output is honestly labeled
measurement-machinery presence, not demonstrated impact.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_default_paths_resolve():
    from scripts.feature_effectiveness.scorer import FeatureEffectivenessScorer
    s = FeatureEffectivenessScorer()
    assert os.path.isdir(s.scripts_dir), "default scripts_dir must exist"
    assert s.scripts_dir.endswith(os.sep + "scripts")
    assert not s.scripts_dir.endswith(os.path.join("scripts", "scripts"))
    assert os.path.isdir(s.tests_dir)


def test_scorer_runs_end_to_end():
    from scripts.feature_effectiveness.scorer import FeatureEffectivenessScorer
    res = FeatureEffectivenessScorer().compute_feature_effectiveness()
    assert isinstance(res, dict)


def test_bare_keyword_no_credit():
    from scripts.feature_effectiveness.scorer import FeatureEffectivenessScorer
    s = FeatureEffectivenessScorer()
    assert not s._check_impact_metric("this computes a score and metric")
    assert s._check_impact_metric("def compute_security_score(self):")


def test_honest_evidence_labeling():
    from scripts.feature_effectiveness.scorer import FeatureEffectivenessScorer
    res = FeatureEffectivenessScorer().compute_feature_effectiveness()
    assert res.get("evidence_type") == "measurement_machinery_presence"
    assert res.get("demonstrated_impact") is False
