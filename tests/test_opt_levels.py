"""Tests for the fixed-maximum protection posture."""

import argparse

import pytest

from obfuscator.opt_levels import ALL_FLAGS, LEVELS, apply_to_args, describe, resolve


def test_only_maximum_level_exists():
    assert set(LEVELS) == {5}
    cfg = resolve(5)
    assert set(cfg.keys()) == set(ALL_FLAGS)
    assert all(v is True for v in cfg.values())


def test_default_resolution_is_maximum():
    assert resolve() == resolve(5)
    assert all(resolve().values())


def test_resolve_rejects_submaximum_and_bad_levels():
    for level in (0, 1, 2, 3, 4, 6, -1):
        with pytest.raises(ValueError):
            resolve(level)


def test_apply_to_args_sets_fixed_maximum_attrs():
    args = argparse.Namespace()
    out = apply_to_args(args)
    assert out is args
    for flag in ALL_FLAGS:
        assert getattr(args, flag) is True
    assert args.opt_level == 5
    assert isinstance(describe(5), str) and "fixed maximum" in describe(5)
    assert "off: none" in describe(5)
