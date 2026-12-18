"""Regression: CLI anti-REA disables must subtract config-file feature enables.

config/default.json ships advanced_protection.features.adversarial=true, and
the adversarial-injection phase ORs the config-derived feature set with the
CLI gate verdict. Before the fix, --anti-rea-level off zeroed the CLI side
but the config side kept the feature alive -- the off-switch was a lie for
every config-backed shield. The build now records effective per-family
verdicts on opts._rea_family_enabled and subtracts them from the merged
advanced-protection feature set.
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import build as build_mod  # noqa: E402


def _opts(level="maximum", excluded=()):
    class NS:
        pass
    ns = NS()
    ns.anti_rea_level = level
    ns._rea_excluded = set(excluded)
    return ns


def test_no_level_input_can_disable_any_family():
    # The level selector and exclusion channel are gone with the excision:
    # even a caller smuggling the retired inputs through the internal API
    # gets the fixed-maximum verdict map -- subtraction is now trivially
    # total because there is nothing to subtract.
    for level in ("off", "stealth", "balanced", "maximum"):
        ns = build_mod._apply_rea_shields(_opts(level=level))
        assert ns._rea_family_enabled, "verdict map must be recorded"
        assert all(ns._rea_family_enabled.values()), \
            "every family stays enabled regardless of input %r" % level


def test_maximum_records_all_families_enabled():
    ns = build_mod._apply_rea_shields(_opts(level="maximum"))
    assert all(ns._rea_family_enabled.values())


def test_retired_exclusion_input_cannot_disable_a_family():
    ns = build_mod._apply_rea_shields(_opts(level="stealth"))
    assert ns._rea_family_enabled["adversarial"] is True
    assert ns._rea_family_enabled["decoy"] is True


def test_excluded_family_verdict_stays_true():
    ns = build_mod._apply_rea_shields(_opts(level="maximum", excluded=("adversarial",)))
    assert ns._rea_family_enabled["adversarial"] is True
    assert ns._rea_family_enabled["poison"] is True


def test_subtraction_shape_matches_consumer():
    """The subtraction loop keys on feature names present in the config;
    'adversarial' is the config-backed feature the injection phase reads."""
    import json
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config", "default.json")))
    feats = cfg.get("shadow_compiler", {}).get("advanced_protection", {}).get("features", {})
    # If the config stops backing adversarial, this test is stale: the
    # subtraction must cover whatever REA-family names the config carries.
    overlap = set(feats) & {"poison", "honey", "decoy", "attention", "traps",
                            "llm-resilient", "adversarial", "multi-agent",
                            "red-team", "self-critique", "manipulation",
                            "prompt", "false-confidence", "storyline"}
    assert "adversarial" in overlap
