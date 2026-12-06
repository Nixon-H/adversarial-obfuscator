"""LA-396 regression pins: erasure configurations beyond GF(256) capacity
fail with the documented bound, never a bare IndexError."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.distributed.multi_binary import (  # noqa: E402
    MultiBinaryDistributor, _erasure_encode)


def test_boundary_254_plus_2_works():
    shares = _erasure_encode(b"abc", 2, 254)
    assert len(shares) == 254


def test_beyond_capacity_clear_error():
    with pytest.raises(ValueError, match="GF\\(256\\) capacity"):
        _erasure_encode(b"abc", 2, 255)


def test_no_index_error_anywhere_in_range():
    # sweep the boundary region: every over-capacity combination raises
    # ValueError, none escapes as IndexError
    for num_shares in (253, 254, 255, 256, 300):
        for threshold in (2, 3, 4):
            try:
                _erasure_encode(b"abc", threshold, num_shares)
            except ValueError:
                pass
            except IndexError:
                raise AssertionError(
                    f"IndexError at num_shares={num_shares} "
                    f"threshold={threshold}")


def test_exact_capacity_boundary():
    # num_shares + threshold == 256 is the largest valid configuration
    shares = _erasure_encode(b"abc", 2, 254)
    assert len(shares) == 254
    with pytest.raises(ValueError):
        _erasure_encode(b"abc", 3, 254)  # 254+3 = 257 > 256


def test_distribute_validates_before_work():
    d = MultiBinaryDistributor()
    with pytest.raises(ValueError, match="GF\\(256\\) capacity"):
        d.distribute([b"frag"], num_binaries=255, threshold=2)


def test_normal_distribute_unaffected():
    d = MultiBinaryDistributor()
    out = d.distribute([b"frag1", b"frag2"], num_binaries=4, threshold=2)
    assert out is not None
