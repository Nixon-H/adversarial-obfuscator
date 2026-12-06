"""LA-1118: subset-sum MITM must return the full witness.

The solver returned only the high-half index combination, discarding the
low half -- the "solution" could not validate or reconstruct the subset.
The witness is now both halves concatenated, verifiable by the caller.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench.transform_solvers import _meet_in_the_middle  # noqa: E402


def test_witness_reconstructs_the_target_sum():
    values = [3, 7, 11, 13, 17, 23, 29, 31]
    target = 3 + 11 + 23 + 29
    witness, timed_out = _meet_in_the_middle(values, target)
    assert witness is not None and not timed_out
    assert witness, "witness must not be an empty tuple for a real solution"
    assert sum(values[i] for i in witness) == target, \
        "the witness must actually reconstruct the subset -- LA-1118"
    assert all(0 <= i < len(values) for i in witness)


def test_witness_spans_both_halves_when_the_solution_does():
    # pick a target that REQUIRES indices in both halves of the split
    values = [101, 103, 107, 109, 211, 223, 227, 229]
    half = len(values) // 2
    target = values[0] + values[half]  # one low index, one high index
    witness, _ = _meet_in_the_middle(values, target)
    assert witness is not None
    assert sum(values[i] for i in witness) == target


def test_unsolvable_returns_none():
    values = [4, 8, 16, 32]
    witness, timed_out = _meet_in_the_middle(values, 7)
    assert witness is None and not timed_out
