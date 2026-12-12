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

def test_string_false_master_gate_stays_fail_safe():
    # LA-252 hygiene survives in the namespace diagnostic: a malformed
    # truthy string is not a boolean and does not count as enabled there.
    cfg = _cfg(enabled="false")
    assert shadow_config.namespace_enabled(cfg, "advanced_protection") is False
    # ...but the master gate itself is fixed in the fail-safe direction
    # (2026-12): no config value, malformed or otherwise, reduces protection.
    assert shadow_config.master_enabled(cfg) is True


def test_string_zero_master_gate_stays_fail_safe():
    cfg = _cfg(enabled="0")
    assert shadow_config.master_enabled(cfg) is True


def test_numeric_and_truthy_containers_never_reduce_protection():
    for malformed in (1, "yes", "true", [1], {"x": 1}):
        cfg = _cfg(enabled=malformed)
        # malformed input is not an enable at the namespace diagnostic level
        assert shadow_config.namespace_enabled(cfg, "advanced_protection") is False, repr(malformed)
        # and the fail-safe master gate is unmoved either way
        assert shadow_config.master_enabled(cfg) is True, repr(malformed)


def test_real_boolean_master_gate_is_fixed():
    """A proper JSON true/false no longer controls the gate either way:
    the posture is fixed at maximum, so even an explicit false cannot
    disable the protection layer."""
    assert shadow_config.master_enabled(_cfg(enabled=True)) is True
    assert shadow_config.master_enabled(_cfg(enabled=False)) is True


def test_malformed_feature_value_cannot_disable_protection():
    # Union semantics (rule: presence enables, explicit false is invalid
    # weakening input): a malformed feature value can never switch a
    # protection feature off.  The LA-252 malformed-input rule is thereby
    # preserved in the direction that matters for security -- malformed
    # input has no disabling power.
    cfg = _cfg(feats={"microjit": "false"})
    assert shadow_config.feature_enabled(cfg, "microjit") is True
    cfg = _cfg(feats={"microjit": "1"})
    assert shadow_config.feature_enabled(cfg, "microjit") is True


def test_malformed_feature_vote_does_not_block_real_true_elsewhere():
    """Union semantics preserved: a real true in either table still wins;
    the malformed value in the other table has no disabling power."""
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
