"""Regression pins for the no-weakening-input contract.

The transform engine keeps a non-strict diagnostic composition mode for
isolated unit tests, but the production path (``strict=True``) must fail
closed when internal callers supply a value whose only meaning is "make this
protection weaker".
"""

import argparse

import pytest

from obfuscator.core.pipeline import ObfuscationTransformer
from obfuscator.core.sources import apply_ast_mutation
from obfuscator.opt_levels import ALL_FLAGS, LEVELS, apply_to_args, describe, resolve


def test_strict_transform_rejects_false_protection_boolean():
    with pytest.raises(ValueError, match="protection transforms are unconditional"):
        apply_ast_mutation("x = 1\n", {"opaque_predicates": False}, strict=True)


@pytest.mark.parametrize("key", ["mba_subs", "cfg_flatten", "dynamic_code", "anti_rea"])
def test_strict_transform_rejects_each_weakening_boolean(key):
    with pytest.raises(ValueError):
        apply_ast_mutation("x = 1\n", {key: False}, strict=True)


def test_strict_transform_rejects_submaximal_mba_level():
    with pytest.raises(ValueError, match="maximum level 3"):
        apply_ast_mutation(
            "x = 1\n", {"mba_subs": True, "mba_level": 2}, strict=True)


def test_strict_transform_rejects_submaximum_rea_level():
    with pytest.raises(ValueError, match="fixed at maximum"):
        apply_ast_mutation(
            "x = 1\n", {"anti_rea": True, "anti_rea_level": "balanced"}, strict=True)


def test_diagnostic_mode_can_still_compose_passes_for_isolated_tests():
    """Non-strict mode is a test/research seam, not a product build path."""
    out, meta = apply_ast_mutation("x = 1\n", {"opaque_predicates": False}, strict=False)
    assert isinstance(out, str)
    assert isinstance(meta, dict)


def test_opt_level_ladder_has_no_submaximum_entries():
    assert set(LEVELS) == {5}
    cfg = resolve(5)
    assert set(cfg) == set(ALL_FLAGS)
    assert all(cfg.values())
    for level in (0, 1, 2, 3, 4, 6, -1):
        with pytest.raises(ValueError):
            resolve(level)


def test_apply_to_args_is_fixed_maximum():
    args = apply_to_args(argparse.Namespace())
    assert args.opt_level == 5
    assert all(getattr(args, flag) is True for flag in ALL_FLAGS)
    assert "off: none" in describe(5)


def test_transformer_rejects_submaximum_opt_level():
    with pytest.raises(ValueError, match="maximum level 5"):
        ObfuscationTransformer(seed=1).transform("x = 1\n", {"opt_level": 4})


def test_config_schema_rejects_false_protection_boolean():
    from scripts.config_schema import ConfigError, validate_config

    with pytest.raises(ConfigError, match="false would disable"):
        validate_config({"shadow_compiler": {"stages": {"obfuscate": False}}})


def test_config_resolution_never_lets_false_disable_a_feature():
    import shadow_config

    cfg = {"shadow_compiler": {"advanced_protection": {
        "enabled": True,
        "features": {"bitslicing": False},
    }}}
    assert shadow_config.feature_enabled(cfg, "bitslicing", default=False) is True


def test_phantom_or_duplicate_features_are_not_in_the_protection_schema():
    from scripts.config_schema import SCHEMA

    assert "shadow_compiler.irgen.semantic_fragmentation" not in SCHEMA
    assert ("shadow_compiler.advanced_protection.features.oram"
            not in SCHEMA)
    assert "shadow_compiler.runtime.static_python" not in SCHEMA
    assert "shadow_compiler.runtime.jit_memory" not in SCHEMA
