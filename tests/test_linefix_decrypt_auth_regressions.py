"""LA-086/087 regression pins: runtime decryption must use random-nonce
authenticated containers — never deterministic nonces, never unauthenticated
plaintext-to-execution."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

DECRYPT_RS = os.path.join(os.path.dirname(__file__), "..", "runtime", "src", "decrypt.rs")


def _src():
    with open(DECRYPT_RS) as f:
        return f.read()


def test_deterministic_nonce_derivation_deleted():
    """LA-086: make_nonce derived CTR nonces from key+context — keystream
    reuse across ciphertexts. The derivation must not exist."""
    src = _src()
    assert "fn make_nonce" not in src
    assert "make_nonce(" not in src


def test_random_nonce_carried_in_band():
    """The wire format carries a random per-message nonce filled by the
    crate CSPRNG."""
    src = _src()
    assert "crate::random::fill_random(&mut iv)?" in src
    # format documentation present
    assert "16-byte random nonce" in src


def test_authentication_before_use():
    """LA-087: magic + constant-time digest verification must gate every
    plaintext release."""
    src = _src()
    assert "AUTH_CONTAINER_MAGIC" in src
    assert "crate::timing::timing_safe_compare(&digest, stored_digest)" in src
    # all three check variants route through the authenticated core
    for fn in ("decrypt_with_hpc_check", "decrypt_with_proof_check", "decrypt_with_history_bound"):
        idx = src.index("pub fn " + fn)
        tail = src[idx:idx + 1400]
        assert "decrypt_authenticated_blob" in tail, fn


def test_jit_decrypt_authenticates_before_compile():
    """The JIT path must verify before any byte reaches compilation."""
    src = _src()
    idx = src.index("pub fn decrypt_and_jit")
    tail = src[idx:idx + 2600]
    auth_pos = tail.index("decrypt_authenticated_blob")
    compile_pos = tail.index("polymorphic_jit_compile") if "polymorphic_jit_compile" in tail else tail.index("JitCode::new")
    assert auth_pos < compile_pos


def test_no_raw_ctr_output_returned():
    """Raw aes_256_ctr_decrypt output must not be returned directly by the
    check variants (the pre-fix unauthenticated shape)."""
    src = _src()
    idx = src.index("pub fn decrypt_with_hpc_check")
    tail = src[idx:idx + 900]
    assert "aes_256_ctr_decrypt(&mut data" not in tail
