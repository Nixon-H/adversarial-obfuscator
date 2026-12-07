"""LA-1600 regression pins: chain-state-bound fragment authentication."""
import sys

import pytest

sys.path.insert(0, ".")
from scripts.fragment.fragment_compiler import FragmentCompiler


def _c():
    c = FragmentCompiler.__new__(FragmentCompiler)
    c.chain_key = b"k" * 32
    return c


def test_la1600_correct_chain_positive_control():
    c = _c()
    enc, plen, _ = c.encrypt_single(0, b"payload", prev_output=None)
    assert c.decrypt_fragment(enc, 0, prev_output=None, plaintext_len=plen) == b"payload"


def test_la1600_wrong_chain_state_raises():
    c = _c()
    enc, plen, _ = c.encrypt_single(0, b"payload", prev_output=None)
    with pytest.raises(ValueError):
        c.decrypt_fragment(enc, 0, prev_output=b"wrongstate", plaintext_len=plen)


def test_la1600_correct_chain_state_for_nonzero_fragment():
    c = _c()
    enc, plen, _ = c.encrypt_single(1, b"second", prev_output=b"realchain")
    assert c.decrypt_fragment(enc, 1, prev_output=b"realchain", plaintext_len=plen) == b"second"
    with pytest.raises(ValueError):
        c.decrypt_fragment(enc, 1, prev_output=None, plaintext_len=plen)
