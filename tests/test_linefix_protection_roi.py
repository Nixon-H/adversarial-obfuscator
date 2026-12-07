"""LA-775/776 regression pins: ROI discovery honesty and uncalibrated declarations."""
import sys

sys.path.insert(0, ".")
from scripts.protection_roi.engine import ProtectionROIEngine


def test_la775_no_arbitrary_cap(tmp_path):
    for i in range(105):
        (tmp_path / ("watermark_variant_%03d.py" % i)).write_text("# v\n")
    feats = ProtectionROIEngine(str(tmp_path))._discover_protection_features()
    assert len(feats) > 100


def test_la775_substring_false_matches_excluded(tmp_path):
    (tmp_path / "watermark_embed.py").write_text("# impl\n")
    (tmp_path / "remove_watermark.py").write_text("# removal\n")
    (tmp_path / "test_watermark.py").write_text("# test\n")
    names = [f["feature_name"] for f in
             ProtectionROIEngine(str(tmp_path))._discover_protection_features()]
    assert "watermark_embed" in names
    assert "remove_watermark" not in names
    assert "test_watermark" not in names


def test_la776_uncalibrated_declaration():
    src = open("scripts/protection_roi/engine.py").read()
    assert "uncalibrated_heuristic_index_not_a_measurement" in src
    assert "unweighted_mean_of_heterogeneous_pseudo_scores" in src
    assert "discovery_cap" in src


def test_la776_no_discovery_cap_constant():
    src = open("scripts/protection_roi/engine.py").read()
    assert "features[:100]" not in src
