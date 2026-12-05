"""LA-085 regression pins: crypto-CFG authorization must use keyed
encrypt-then-MAC, never an unkeyed digest inside malleable CTR."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "crypto_cfg.rs")).read()


def test_hmac_replaces_unkeyed_digest():
    src = _src()
    assert "fn hmac_sha256" in src
    # the unkeyed payload digest is gone from the wire construction
    idx = src.index("fn encrypt_block_data")
    block = src[idx:idx + 1800]
    assert "sha256(plaintext)" not in block


def test_verify_before_decrypt():
    """The tag check must precede decryption — no decryption oracle."""
    src = _src()
    idx = src.index("fn check_block_authorization")
    block = src[idx:idx + 2600]
    mac_pos = block.index("timing_safe_compare")
    dec_pos = block.index("aes_256_ctr_decrypt")
    assert mac_pos < dec_pos, "authentication must precede decryption"


def test_mac_key_domain_separated():
    src = _src()
    assert '"mac"' in src or "b\"mac\"" in src


def test_tamper_tests_in_crate():
    src = _src()
    assert "tampered_ciphertext_is_rejected" in src
    assert "hmac_sha256_matches_reference" in src
