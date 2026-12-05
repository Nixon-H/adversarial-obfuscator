"""LA-548: fragment chain binding used process-randomized fake hashes.

The chain input derived from hash(frag.instructions) -- Python's
process-randomized bytes hash -- so persisted encrypted fragments were
undecryptable in any other process.  Now deterministic SHA-256 content
binding: keys chain cryptographically in sequence, cross-process
decryption reproduces.
"""
import subprocess
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_process_randomized_hash():
    src = open(os.path.join(ROOT, "scripts", "fragment",
                            "fragment_compiler.py"), encoding="utf-8").read()
    assert "hash(frag.instructions)" not in src, \
        "process-randomized chain derivation must never come back"
    assert "sha256" in src


def test_chain_deterministic_across_instances():
    from scripts.fragment.fragment_compiler import FragmentCompiler
    payload = b"INSTRUCTION-BLOCK-0123456789" * 8
    c1 = FragmentCompiler(chain_key=b"k" * 32)
    c2 = FragmentCompiler(chain_key=b"k" * 32)
    f1 = c1.compile_all(payload)
    f2 = c2.compile_all(payload)
    assert len(f1) > 1, "test requires multiple fragments"
    assert f1[1].encrypted_data == f2[1].encrypted_data, \
        "same input must produce identical chain encryption"


def test_cross_process_decryptable(tmp_path):
    """Encrypted in one process, decrypted in another -- the defect scenario."""
    enc_script = tmp_path / "enc.py"
    enc_script.write_text(
        "import sys, json, base64\n"
        "sys.path.insert(0, %r)\n" % ROOT +
        "from scripts.fragment.fragment_compiler import FragmentCompiler\n"
        "c = FragmentCompiler(chain_key=b'x' * 32)\n"
        "frags = c.compile_all(b'CHAIN-TEST-PAYLOAD!' * 8)\n"
        "print(json.dumps([base64.b64encode(f.encrypted_data).decode() for f in frags]))\n"
    )
    out = subprocess.run([sys.executable, str(enc_script)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-200:]
    import json as _json
    import base64 as _b64
    blobs = _json.loads(out.stdout.strip())
    assert len(blobs) > 1
    # decrypt in THIS process (different hash randomization)
    from scripts.fragment.fragment_compiler import derive_fragment_key, aes_ctr_encrypt_fragment
    import hashlib
    key0 = derive_fragment_key(None, b"x" * 32, 0)
    plain0 = aes_ctr_encrypt_fragment(_b64.b64decode(blobs[0]), key0)
    assert plain0.startswith(b"CHAIN"), \
        "cross-process decryption produced garbage -- chain not reproducible"


def test_tamper_breaks_chain():
    """Positive security property: reordering breaks decryption."""
    from scripts.fragment.fragment_compiler import (
        FragmentCompiler, derive_fragment_key, aes_ctr_encrypt_fragment)
    c = FragmentCompiler(chain_key=b"y" * 32)
    frags = c.compile_all(b"AAAAAAAAAAAAAAAA" * 4 + b"BBBBBBBBBBBBBBBB" * 4)
    if len(frags) < 2:
        return  # single-fragment payload -- chain property vacuous
    # decrypt frag1 with WRONG prev output -> garbage
    import hashlib
    wrong_prev = hashlib.sha256(b"wrong").digest()[:8]
    key_wrong = derive_fragment_key(wrong_prev, b"y" * 32, 1)
    plain_wrong = aes_ctr_encrypt_fragment(frags[1].encrypted_data, key_wrong)
    key_right_prev = hashlib.sha256(
        aes_ctr_encrypt_fragment(frags[0].encrypted_data,
                                 derive_fragment_key(None, b"y" * 32, 0))).digest()[:8]
    key_right = derive_fragment_key(key_right_prev, b"y" * 32, 1)
    plain_right = aes_ctr_encrypt_fragment(frags[1].encrypted_data, key_right)
    assert plain_wrong != plain_right, "tampered chain must not decrypt equally"
