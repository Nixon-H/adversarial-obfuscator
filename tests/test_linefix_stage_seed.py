"""LA-265 regression pin: _stage_seed must derive a genuinely per-stage
seed — two stages never share a deterministic stream in a seeded build,
while each stays reproducible for the same base seed."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts import build as build_mod  # noqa: E402


class _Opts:
    def __init__(self, seed):
        self.seed = seed


def test_distinct_stages_get_distinct_seeds():
    opts = _Opts(seed=1234)
    seeds = {stage: build_mod._stage_seed(opts, stage)
             for stage in ("reasoning-traps", "function-intent", "oram")}
    assert len(set(seeds.values())) == 3, \
        "per-stage seeds collide: %r" % seeds


def test_same_stage_same_seed_is_reproducible():
    a = build_mod._stage_seed(_Opts(seed=42), "oram")
    b = build_mod._stage_seed(_Opts(seed=42), "oram")
    assert a == b


def test_different_base_seed_changes_stage_seed():
    a = build_mod._stage_seed(_Opts(seed=1), "oram")
    b = build_mod._stage_seed(_Opts(seed=2), "oram")
    assert a != b


def test_unseeded_builds_still_get_fresh_entropy():
    a = build_mod._stage_seed(_Opts(seed=None), "oram")
    b = build_mod._stage_seed(_Opts(seed=None), "oram")
    assert isinstance(a, int) and isinstance(b, int)
    # fresh entropy — overwhelmingly distinct (32 bits each)
    assert a != b or build_mod._stage_seed(_Opts(None), "oram") != a


def test_empty_stage_identity_refused():
    """An empty stage identity would recreate the shared-stream defect."""
    with pytest.raises(ValueError):
        build_mod._stage_seed(_Opts(seed=42), "")
    with pytest.raises(ValueError):
        build_mod._stage_seed(_Opts(seed=42), None)


def test_seed_fits_oram_byte_width():
    """The ORAM consumer calls .to_bytes(8) — the derivation must fit."""
    seed = build_mod._stage_seed(_Opts(seed=99), "oram")
    assert 0 <= seed < 2 ** 64
    seed.to_bytes(8, "big")  # must not raise OverflowError


def test_call_sites_pass_stage_identities():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "build.py")).read()
    import re
    bare = [ln for ln in src.splitlines()
            if re.search(r"_stage_seed\(opts\)", ln)]
    assert not bare, "call sites without a stage identity: %r" % bare
