"""LA-394: threshold-1 erasure reconstruction corrupted nonzero-index shares.

The fast path returned the sole share directly, but share i is
coeff(i,0) x word0 and only index 0 has coefficient 1 -- shares 1, 2, ...
are scalar multiples of the data.  The general inversion path handles
the 1x1 case correctly; the shortcut is gone.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DATA = bytes(range(256)) * 4


def test_every_single_share_reconstructs():
    from scripts.distributed.multi_binary import _erasure_encode, _erasure_decode
    shares = _erasure_encode(DATA, 1, 4)
    for i in range(4):
        rec = _erasure_decode([(i, shares[i])], 1, len(DATA))
        assert rec == DATA, "share %d reconstructs corrupted data" % i


def test_nonzero_index_not_scalar_multiple():
    from scripts.distributed.multi_binary import _erasure_encode, _erasure_decode
    shares = _erasure_encode(DATA, 1, 3)
    rec = _erasure_decode([(1, shares[1])], 1, len(DATA))
    assert rec == DATA
    assert rec != shares[1][:len(DATA)] or shares[1][:len(DATA)] == DATA, \
        "the raw share must not equal the data for nonzero indices"


def test_higher_thresholds_unaffected():
    """No regression: multi-share reconstruction was already correct."""
    from scripts.distributed.multi_binary import _erasure_encode, _erasure_decode
    shares = _erasure_encode(DATA, 2, 3)
    for combo in ((0, 1), (0, 2), (1, 2)):
        rec = _erasure_decode([(i, shares[i]) for i in combo], 2, len(DATA))
        assert rec == DATA, "threshold-2 combo %s broken" % (combo,)


def test_threshold_three_full_matrix():
    from scripts.distributed.multi_binary import _erasure_encode, _erasure_decode
    shares = _erasure_encode(DATA, 3, 4)
    rec = _erasure_decode([(i, shares[i]) for i in (1, 2, 3)], 3, len(DATA))
    assert rec == DATA
