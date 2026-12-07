"""LA-843: PathORAM buckets have genuine capacity Z.

bucket_size was accepted but never used: each tree node was a single
optional block rather than a bucket of Z blocks, and eviction placed at
most one block per node -- not the claimed Path-ORAM construction.
"""
import random
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_buckets_are_z_sized_arrays():
    from scripts.runtime.oram_sim import PathORAM
    o = PathORAM(num_blocks=16, bucket_size=4, rng=random.Random(7))
    for level in o.tree:
        for bucket in level:
            assert isinstance(bucket, list) and len(bucket) == 4, \
                "single-block nodes are not Path-ORAM buckets -- LA-843"


def test_access_roundtrips_preserve_data():
    from scripts.runtime.oram_sim import PathORAM
    o = PathORAM(num_blocks=16, bucket_size=4, rng=random.Random(7))
    for trial in range(20):
        addr = trial % 16
        o.access(addr, {"payload": trial})
        assert o.access(addr) == {"payload": trial}


def test_eviction_uses_bucket_capacity():
    """Blocks must reside in the tree, not pile in the stash."""
    from scripts.runtime.oram_sim import PathORAM
    o = PathORAM(num_blocks=16, bucket_size=4, rng=random.Random(11))
    for t in range(200):
        o.access(t % 16, {"v": t})
    held = sum(1 for lvl in o.tree for b in lvl for s in b if s is not None)
    assert held > 0, "eviction never places blocks -- the LA-843 shape"
    assert len(o.stash) <= 32


def test_multi_block_buckets_actually_occur():
    """Genuine capacity means some bucket holds more than one block."""
    from scripts.runtime.oram_sim import PathORAM
    o = PathORAM(num_blocks=16, bucket_size=4, rng=random.Random(11))
    for t in range(200):
        o.access(t % 16, {"v": t})
    multi = any(
        sum(1 for s in b if s is not None) >= 2
        for lvl in o.tree for b in lvl
    )
    assert multi, "at-most-one-per-node placement was the LA-843 defect"


def test_positive_control_reads_after_interleaving():
    """Interleaved write/read traffic must not corrupt block contents."""
    from scripts.runtime.oram_sim import PathORAM
    o = PathORAM(num_blocks=8, bucket_size=4, rng=random.Random(3))
    expected = {}
    for t in range(60):
        addr = t % 8
        o.access(addr, t)
        expected[addr] = t
    for addr, want in expected.items():
        assert o.access(addr) == want


def test_la844_write_none_representable():
    from scripts.runtime.oram_sim import PythonORAM
    o = PythonORAM(num_blocks=16)
    o.write(3, None)
    assert o.read(3) is None


def test_la844_value_roundtrip():
    from scripts.runtime.oram_sim import PythonORAM
    o = PythonORAM(num_blocks=16)
    o.write(4, {"x": 1})
    assert o.read(4) == {"x": 1}


def test_la844_access_compat():
    from scripts.runtime.oram_sim import PythonORAM
    o = PythonORAM(num_blocks=16)
    o.access(5, {"y": 2})
    assert o.access(5) == {"y": 2}
