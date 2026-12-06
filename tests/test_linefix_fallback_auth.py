"""LA-397 regression pin: the no-cryptography fallback must authenticate."""
import sys

sys.path.insert(0, ".")
import scripts.distributed.multi_binary as mb
from scripts.distributed.multi_binary import MultiBinaryDistributor


def test_fallback_rejects_tampered_ciphertext():
    orig = mb.AESGCM
    mb.AESGCM = None
    try:
        d = MultiBinaryDistributor(master_secret=b"x" * 32)
        frags = [b"abcdef"]
        binaries, index = d.distribute(frags, 3, 1)
        assert d.reconstruct(binaries) == frags, "fallback positive control"
        tb = []
        for b in binaries:
            bb = bytearray(b)
            bb[len(bb) - 40] ^= 1
            tb.append(bytes(bb))
        try:
            rec = d.reconstruct(tb)
            raise AssertionError(f"tampered fallback ciphertext must not reconstruct: {rec}")
        except ValueError:
            pass
    finally:
        mb.AESGCM = orig


def test_fallback_carries_hmac_in_live_code():
    src = open("scripts/distributed/multi_binary.py").read()
    assert 'hashlib.sha256(key + b"\\x00mac")' in src or "mac_key" in src
    assert "compare_digest" in src
