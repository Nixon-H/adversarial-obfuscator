"""LA-550 regression pins: authenticated fragment encryption."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.fragment.fragment_compiler import FragmentCompiler


def _compiler():
    c = FragmentCompiler.__new__(FragmentCompiler)
    c.chain_key = b"k" * 32
    return c


def test_la550_roundtrip_positive_control():
    c = _compiler()
    enc, plen, _ = c.encrypt_single(0, b"hello fragment plaintext")
    assert c.decrypt_fragment(enc, 0, plaintext_len=plen) == b"hello fragment plaintext"


def test_la550_bitflip_rejected():
    c = _compiler()
    enc, plen, _ = c.encrypt_single(0, b"some instructions here")
    bad = bytearray(enc)
    bad[0] ^= 0xFF
    with pytest.raises(ValueError):
        c.decrypt_fragment(bytes(bad), 0, plaintext_len=plen)


def test_la550_wrong_fragment_id_rejected():
    c = _compiler()
    enc, plen, _ = c.encrypt_single(0, b"payload bytes here")
    with pytest.raises(ValueError):
        c.decrypt_fragment(enc, 5, plaintext_len=plen)


def test_la550_truncated_rejected():
    c = _compiler()
    enc, plen, _ = c.encrypt_single(0, b"payload bytes here")
    with pytest.raises(ValueError):
        c.decrypt_fragment(enc[:20], 0, plaintext_len=plen)
