"""LA-556 regression pins: authenticated micro-fragment encryption."""
import sys

sys.path.insert(0, ".")
from scripts.fragment.micro_fragment import MicroFragmentExecutor


def test_la556_tampered_ciphertext_rejected():
    ex = MicroFragmentExecutor(master_key=b"k" * 32)
    frags = ex.fragment_code("x = 1\ny = 2\n")
    f0 = frags[0]
    f0.encrypted[0] ^= 0xFF
    assert not ex.verify_fragment(f0), "bit-flipped ciphertext must fail authentication"


def test_la556_positive_control_verifies():
    ex = MicroFragmentExecutor(master_key=b"k" * 32)
    frags = ex.fragment_code("x = 1\n")
    assert ex.verify_fragment(frags[0])


def test_la556_index_tampering_rejected():
    ex = MicroFragmentExecutor(master_key=b"k" * 32)
    frags = ex.fragment_code("x = 1\n")
    frags[0].index = 7
    assert not ex.verify_fragment(frags[0]), "position tampering must fail"


def test_la556_missing_tag_fails_closed():
    ex = MicroFragmentExecutor(master_key=b"k" * 32)
    frags = ex.fragment_code("x = 1\n")
    frags[0].auth_tag = bytearray(b"")
    assert not ex.verify_fragment(frags[0]), "legacy tagless fragments must fail closed"
