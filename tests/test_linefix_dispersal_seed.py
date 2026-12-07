"""LA-708 regression pins: dispersal seed controls reproducible slice shape."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.payload.dispersal import PayloadDisperser  # noqa: E402


def _source(count=12):
    return "def work():\n" + "".join(
        "    x%d = %d\n" % (i, i) for i in range(count)) + "    return x0\n"


def _shapes(seed, count=12, num_slices=4):
    disperser = PayloadDisperser(seed=seed)
    slices = disperser.disperse(_source(count), num_slices=num_slices)
    return [s.source for s in slices], disperser


def test_same_seed_reproduces_identical_slices():
    first, _ = _shapes(1234)
    second, _ = _shapes(1234)
    assert first == second


def test_distinct_seeds_change_slice_boundaries_without_permuting_statements():
    seed0, _ = _shapes(0)
    seed1, _ = _shapes(1)
    assert seed0 != seed1
    # Every slice remains non-empty and in original statement order.  The
    # variability is boundary shape, not semantic reordering.
    for slices in (seed0, seed1):
        assert len(slices) == 4
        positions = []
        for text in slices:
            indices = [
                int(line.split(" = ")[0].strip()[1:])
                for line in text.splitlines()
                if line.startswith("    x") and " = " in line
                and line.split(" = ")[0].strip()[1:].isdigit()
                and line.split(" = ", 1)[1].strip().isdigit()
            ]
            assert indices == sorted(indices)
            positions.extend(indices)
        # Each simple assignment appears in exactly one slice, so coverage
        # remains complete and disjoint despite seed-dependent boundaries.
        assert sorted(set(positions)) == list(range(12))


def test_seed_zero_is_honored_not_replaced_by_randomness():
    disperser = PayloadDisperser(seed=0)
    assert disperser.seed == 0
    first = [s.source for s in disperser.disperse(_source(), num_slices=4)]
    again = [s.source for s in PayloadDisperser(seed=0).disperse(_source(), num_slices=4)]
    assert first == again


def test_seed_surfaces_in_summary_with_honest_semantics():
    _, disperser = _shapes(99)
    summary = disperser.get_dispersal_summary()
    assert summary["seed"] == 99
    assert summary["seed_semantics"] == (
        "deterministic_statement_partition_boundaries_not_cryptographic_randomness")


@pytest.mark.parametrize("bad_seed", [True, "42", 1.5])
def test_non_integer_or_boolean_seed_rejected(bad_seed):
    with pytest.raises(TypeError):
        PayloadDisperser(seed=bad_seed)
