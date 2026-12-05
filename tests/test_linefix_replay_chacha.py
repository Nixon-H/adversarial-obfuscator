"""LA-078 regression pins: replay-poison crypto must be genuine ChaCha20,
not homebrew xor-rotate."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "replay_poison.rs")).read()


def test_homebrew_gone():
    src = _src()
    assert "xor_rotate" not in src
    assert "not real ChaCha" not in src


def test_rfc8439_structure_present():
    src = _src()
    # sigma constant words
    assert "0x61707865" in src and "0x6b206574" in src
    # 20 rounds = 10 double rounds
    assert "for _ in 0..10" in src
    # quarter-round rotation constants per RFC
    assert "rotate_left(16)" in src and "rotate_left(7)" in src


def test_nonce_mask_is_keystream_not_lcg():
    src = _src()
    idx = src.index("fn update_chacha_nonce")
    block = src[idx:idx + 900]
    assert "chacha20_block" in block
    assert "entropy_bytes[i % 8]" not in block


def test_reference_vector_pinned_in_crate():
    """The crate's own tests pin byte-exact agreement with the Python
    cryptography reference implementation."""
    src = _src()
    assert "chacha20_block_matches_reference_vector" in src
    assert "0xf7, 0x67, 0x1b, 0x84" in src
