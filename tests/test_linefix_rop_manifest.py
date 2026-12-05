"""LA-276: encrypted ROP manifests could never be decrypted.

stage_rop_compile generated a fresh os.urandom key, encrypted each chain,
and then destroyed the key ("<withheld>") -- while the plaintext chain
sat in the same manifest, so the encryption protected nothing even in
principle, and no consumer of the encrypted field exists anywhere (the
runtime uses the PayloadDisperser channel).  The fix removes the theatre:
the manifest is honestly plaintext build evidence.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src():
    return open(os.path.join(ROOT, "scripts", "stages", "stage08_rop.py"),
                encoding="utf-8").read()


def test_no_throwaway_key_encryption_survives():
    src = _src()
    assert "generate_encrypted_rop_blob" not in src, (
        "the undecryptable-by-design blob generation must not come back")
    assert "enc_key" not in src, (
        "the key dance (generate, use once, destroy) must not come back")


def test_manifest_is_honestly_labelled():
    src = _src()
    assert "plaintext evidence" in src, (
        "the manifest must carry the honest plaintext-evidence note")


def test_plaintext_chain_evidence_preserved():
    """No feature removal: the genuine chain evidence stays available."""
    src = _src()
    assert 'compiled[fname] = {' in src or "compiled[fname] = {" in src
    assert '"chain": chain' in src or "'chain': chain" in src, (
        "the plaintext chain evidence must survive -- only the pretend "
        "encryption was removed")
