"""LA-527/528 regression pins: recursive collision-safe discovery, scoped association."""
import sys

sys.path.insert(0, ".")
from scripts.feature_effectiveness.scorer import (
    FeatureEffectivenessScorer, _filename_mentions_feature)


def test_la527_colliding_basenames_all_discovered():
    feats = FeatureEffectivenessScorer()._discover_features()
    from collections import Counter
    names = Counter(f["feature_name"] for f in feats)
    dupes = {k: v for k, v in names.items() if v > 1}
    assert len(dupes) > 0, "same-named files in different packages must ALL be discovered"
    qualified = [f.get("qualified_name") for f in feats]
    assert len(set(qualified)) == len(qualified), "qualified keys must be unique"


def test_la527_nested_modules_discovered():
    feats = FeatureEffectivenessScorer()._discover_features()
    # discovery is recursive now: total well exceeds the old top-level-only count
    assert len(feats) > 100


def test_la528_token_scoped_matching():
    assert _filename_mentions_feature("test_watermark.py", "watermark")
    assert _filename_mentions_feature("test_cfg_flatten.py", "cfg_flatten")
    assert not _filename_mentions_feature("test_acfg_flatten.py", "cfg_flatten")


def test_la528_noise_and_short_rejected():
    assert not _filename_mentions_feature("test_memory.py", "mem")
    assert not _filename_mentions_feature("test_vm.py", "vm"), \
        "names shorter than 4 chars never associate by filename"
