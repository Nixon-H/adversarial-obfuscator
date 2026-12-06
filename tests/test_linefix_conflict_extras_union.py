"""LA-367 regression pins: configuration conflict warnings must inspect
the extras feature table exactly as canonical resolution does (R3 union
across main features and extras.features)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.config_schema import check_conflicts  # noqa: E402


def _clean(features, extras):
    return {"shadow_compiler": {"advanced_protection": {
        "enabled": False,
        "features": features,
        "extras": {"features": extras}}}}


def test_extras_only_feature_triggers_master_gate_warning():
    """The finding witness: master gate false, every main feature false,
    extras.features.bitslicing true must warn — the union semantics
    treat the feature as enabled."""
    warns = check_conflicts(_clean({"bitslicing": False}, {"bitslicing": True}))
    assert any("master gate" in w for w in warns), warns


def test_all_tables_false_no_warning():
    warns = check_conflicts(_clean({"bitslicing": False}, {"bitslicing": False}))
    assert not any("master gate" in w for w in warns), warns


def test_main_table_still_detected():
    warns = check_conflicts(_clean({"bitslicing": True}, {"bitslicing": False}))
    assert any("master gate" in w for w in warns), warns


def test_feature_specific_warnings_see_extras():
    """_feat() must match keys present only in the extras table."""
    # pin the union behavior structurally: a key ONLY in extras resolves
    # as enabled for conflict purposes
    clean = {"shadow_compiler": {"advanced_protection": {
        "enabled": False,
        "features": {},
        "extras": {"features": {"mutation_engines": True}}}}}
    warns = check_conflicts(clean)
    assert any("master gate" in w for w in warns), warns


def test_missing_extras_table_tolerated():
    clean = {"shadow_compiler": {"advanced_protection": {
        "enabled": True, "features": {}}}}
    # must not raise
    check_conflicts(clean)
