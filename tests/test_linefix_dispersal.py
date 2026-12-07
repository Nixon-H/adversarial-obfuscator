"""LA-707 regression pins: dispersal merge-chain and conflict detection."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.payload.dispersal import PayloadDisperser


def test_la707_merge_chain_sequential():
    d = PayloadDisperser(seed=1)
    src = "def work():\n    a = 1\n    b = a + 1\n    c = b + 1\n    return c\n"
    d.disperse(src)
    mps = d.create_merge_points()
    if len(d.slices) >= 3:
        indices = [mp.slice_indices for mp in mps]
        # every adjacent pair must appear: chain not disjoint pairs
        for i in range(len(d.slices) - 1):
            assert [i, i + 1] in indices or [d.slices[i].index, d.slices[i + 1].index] in indices


def test_la707_conflict_fails_closed():
    d = PayloadDisperser(seed=1)
    with pytest.raises(ValueError):
        d._default_merge({0: {"x": 1}, 1: {"x": 2}})


def test_la707_agreement_merges():
    d = PayloadDisperser(seed=1)
    r = d._default_merge({0: {"x": 1}, 1: {"x": 1, "y": 5}})
    assert r == {"x": 1, "y": 5}


def test_la707_single_producer_keys_merge():
    d = PayloadDisperser(seed=1)
    r = d._default_merge({0: {"x": 1}, 1: {"y": 2}})
    assert r == {"x": 1, "y": 2}
