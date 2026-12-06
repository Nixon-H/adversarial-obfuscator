"""LA-252/253 regression pins: malformed config values must resolve off
under the canonical malformed-input rule, never truthy-enable — and a
malformed non-dict extras.features must resolve absent, not crash."""
import shadow_config


def _cfg(enabled=True, feats=None, extras=None):
    ap = {"enabled": enabled, "features": dict(feats or {})}
    if extras is not None:
        ap["extras"] = extras
    return {"shadow_compiler": {"advanced_protection": ap}}


# ── LA-252: truthy malformed strings must not resolve enabled ─────────

def test_string_false_does_not_enable_master_gate():
    cfg = _cfg(enabled="false")
    assert shadow_config.namespace_enabled(cfg, "advanced_protection") is False
    assert shadow_config.master_enabled(cfg) is False


def test_string_zero_does_not_enable_master_gate():
    cfg = _cfg(enabled="0")
    assert shadow_config.master_enabled(cfg) is False


def test_numeric_and_truthy_containers_do_not_enable():
    for malformed in (1, "yes", "true", [1], {"x": 1}):
        cfg = _cfg(enabled=malformed)
        assert shadow_config.master_enabled(cfg) is False, repr(malformed)


def test_real_boolean_true_still_enables():
    """Feature preservation: a proper JSON true remains the only enable."""
    assert shadow_config.master_enabled(_cfg(enabled=True)) is True
    assert shadow_config.master_enabled(_cfg(enabled=False)) is False


def test_malformed_feature_value_does_not_enable_feature():
    cfg = _cfg(feats={"microjit": "false"})
    assert shadow_config.feature_enabled(cfg, "microjit") is False
    cfg = _cfg(feats={"microjit": "1"})
    assert shadow_config.feature_enabled(cfg, "microjit") is False


def test_malformed_feature_vote_does_not_block_real_true_elsewhere():
    """Union semantics preserved: a real true in either table still wins;
    strictness only strips the malformed value's false enablement."""
    cfg = _cfg(feats={"tee": "false"},
               extras={"enabled": True, "features": {"tee": True}})
    assert shadow_config.feature_enabled(cfg, "tee") is True


def test_extras_enabled_strictness():
    cfg = _cfg(extras={"enabled": "false", "features": {}})
    assert shadow_config.resolve_extras(cfg)["enabled"] is False


# ── LA-253: malformed non-dict extras.features must not crash ─────────

def test_list_extras_features_resolves_absent_not_crash():
    cfg = _cfg(feats={"microjit": True},
               extras={"enabled": True, "features": ["microjit", "tee"]})
    merged = shadow_config.resolve_features(cfg)  # must not raise
    assert merged.get("microjit") is True
    assert "tee" not in merged or merged["tee"] is False


def test_string_extras_features_resolves_absent_not_crash():
    cfg = _cfg(extras={"enabled": True, "features": "tee"})
    merged = shadow_config.resolve_features(cfg)
    assert isinstance(merged, dict)


def test_null_extras_features_resolves_absent():
    cfg = _cfg(extras={"enabled": True, "features": None})
    merged = shadow_config.resolve_features(cfg)
    assert isinstance(merged, dict)


def test_resolve_extras_view_tolerates_malformed_features():
    cfg = _cfg(extras={"enabled": True, "features": [1, 2, 3]})
    view = shadow_config.resolve_extras(cfg)
    assert view["features"] == {}
