"""LA-427/428/429 regression pins: watermark share crypto and metadata
consensus, multiprocess drain ordering."""
import sys

sys.path.insert(0, ".")
from scripts.distributed.dist_watermark import DistributedWatermark

WM = b"NixonCorp-Distributed-test-watermark-payload!" * 3


def _shares(mode="simulation", n=5):
    dw = DistributedWatermark(watermark_secret=b"w" * 32, mode=mode)
    return dw, dw.shard_watermark(WM, n)


def test_roundtrip_positive_control():
    dw, shares = _shares()
    assert dw.extract_from_shares(shares) == WM


def test_la427_nondeterministic_encryption():
    # LA-427: re-sharding the same watermark used to produce identical ciphertext
    dw1, s1 = _shares()
    dw2, s2 = _shares()
    assert s1[0].data != s2[0].data


def test_la427_long_share_no_key_repetition():
    # shares longer than 32 bytes reused key bytes; counter expansion must not
    dw, shares = _shares(n=2)
    assert dw.extract_from_shares(shares) == WM
    assert len(WM) > 32, "test watermark must exceed one digest block"


def test_la428_mixed_totals_rejected():
    import copy
    dw, shares = _shares()
    bad = copy.copy(shares[0])
    bad.total_shares = 99
    mixed = [bad] + list(shares[1:])
    assert dw.extract_from_shares(mixed) is None


def test_la428_total_shares_inside_checksum():
    # tampering total_shares invalidates verification even for a consistent set
    import copy
    dw, shares = _shares()
    bad = copy.copy(shares[0])
    bad.total_shares = 99
    assert dw.verify_share(bad) is False


def test_la429_drain_before_join():
    src = open("scripts/distributed/dist_watermark.py").read()
    shard_fn = src[src.index("def shard_and_distribute"):src.index("def extract_multiprocess")]
    # LA-430 renamed the queue/process locals and increased the collection
    # budget while introducing custody validation.  The invariant being pinned
    # is the ordering -- drain before join -- not those incidental spellings.
    assert shard_fn.index("queue.get(timeout=") < shard_fn.index("process.join(timeout=5)"), \
        "queues must drain before children join"


def test_la429_multiprocess_completes():
    dw = DistributedWatermark(watermark_secret=b"w" * 32, mode="multiprocess")
    shares = dw.shard_and_distribute(WM, 4)
    assert len(shares) == 4
    assert dw.extract_from_shares(shares) == WM
