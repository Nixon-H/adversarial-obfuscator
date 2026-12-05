"""LA-074 regression pins: protection subsystems must not derive keys
from public zero constants."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _lib():
    return open(os.path.join(REPO, "runtime", "src", "lib.rs")).read()


def test_no_zero_base_derivations():
    src = _lib()
    for ctx in ["degradation", "replay_poison", "port_entangle", "crypto_cfg"]:
        assert f'derive_seed(&[0u8; 32], b"{ctx}")' not in src, \
            f"{ctx} still keyed by public zeros"


def test_entropy_base_exists_and_is_used():
    src = _lib()
    assert "fn protection_base()" in src
    assert "fill_random" in src
    for ctx in ["degradation", "replay_poison", "port_entangle", "crypto_cfg"]:
        assert f'derive_seed(&protection_base(), b"{ctx}")' in src


def test_entropy_failure_is_fatal_not_fallback():
    """Consistent with random.rs's documented policy: no predictable
    fallback when the OS CSPRNG is unavailable."""
    src = _lib()
    idx = src.index("fn protection_base()")
    block = src[idx:idx + 700]
    assert "expect(" in block
    # no silent zero-continuation: the fill must precede any use
    assert "fill_random(&mut base)" in block


def test_decrypt_sanity_entropy_keyed():
    src = _lib()
    assert "derive_block_key(&[0u8; 32], 0)" not in src
    assert "derive_block_key(&protection_base(), 0)" in src
