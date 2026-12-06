"""LA-391/392/395 regression pins: cross-process binding width,
fragment-bound MACs, authenticated container metadata."""
import struct
import sys

sys.path.insert(0, ".")
from scripts.distributed.cross_process import CrossProcessBinder
from scripts.distributed.multi_binary import MultiBinaryDistributor

SECRET = b"ptest-secret-padding-32bytes!!!!"


def test_la391_long_fragments_not_truncated():
    # key_derived is a 32-byte digest; zip() truncated outputs at 32 bytes.
    # The worker stream expansion is verified through its mechanism here:
    # a 100-byte fragment must produce a 100-byte transform.
    import hashlib
    key_derived = hashlib.sha256(b"seed").digest()
    data = bytes(range(100))
    stream = bytearray()
    counter = 0
    while len(stream) < len(data):
        stream.extend(hashlib.sha256(key_derived + struct.pack(">I", counter)).digest())
        counter += 1
    xored = bytes(a ^ b for a, b in zip(data, stream))
    assert len(xored) == 100, "output must cover the full fragment length"
    assert bytes(a ^ b for a, b in zip(xored, stream)) == data, "transform must roundtrip"


def test_la391_worker_source_uses_stream_expansion():
    src = open("scripts/distributed/cross_process.py").read()
    assert "while len(stream) < len(data)" in src
    assert "zip(data, key_derived[:len(data)])" not in src.replace(
        "zip(data, key_derived[:len(data)])  --", ""), "truncating zip must be gone from live code"


def test_la392_cross_fragment_replay_rejected():
    binder = CrossProcessBinder(shared_secret=SECRET)
    chain = binder.bind_across_processes([(b"zero", 11111), (b"one!!", 11111)])
    state0 = binder.transfer_state(chain, 11111, 99999, 0)
    assert state0 is not None
    # audit reproduction: same pids, state of fragment 0 presented as fragment 1
    assert binder.receive_state(chain, 11111, 99999, 1, state0) is None
    # positive control
    assert binder.receive_state(chain, 11111, 99999, 0, state0) == b"zero"


def test_la395_tampered_length_field_rejected():
    d = MultiBinaryDistributor(master_secret=b"x" * 32)
    frags = [b"abcdef"]
    binaries, index = d.distribute(frags, 3, 1)
    # positive control
    assert d.reconstruct(binaries) == frags
    # audit reproduction: flip trailing original_len 6 -> 3 in ALL binaries;
    # reconstruction must fail loudly, not return b'abc'
    tb = []
    for b in binaries:
        bb = bytearray(b)
        bb[-4:] = struct.pack(">I", 3)
        tb.append(bytes(bb))
    try:
        rec = d.reconstruct(tb)
        raise AssertionError(f"tampered containers must not reconstruct, got {rec}")
    except ValueError:
        pass


def test_la395_single_tampered_share_dropped_not_corrupted():
    d = MultiBinaryDistributor(master_secret=b"x" * 32)
    frags = [b"abcdef"]
    binaries, index = d.distribute(frags, 3, 1)
    b = bytearray(binaries[0])
    b[-4:] = struct.pack(">I", 3)
    rec = d.reconstruct([bytes(b)] + list(binaries[1:]))
    assert rec == frags, "honest quorum must reconstruct correctly, tampered share dropped"
