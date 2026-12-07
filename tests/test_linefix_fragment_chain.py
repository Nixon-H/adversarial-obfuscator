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


def _valid_vm_stream(units=60):
    """Genuinely valid VM instruction stream (LA-551 strict parse).

    opcode 1: 3-byte instruction; opcode 0: 1-byte; opcode 16: 5-byte
    boundary op.  Garbage bytes are correctly refused by the hardened
    compiler, so chain tests must compile real instruction streams.
    """
    stream = bytearray()
    for _ in range(units):
        stream += bytes([1, 0, 0])
        stream += bytes([0])
        stream += bytes([16, 0, 0, 0, 0])
    return bytes(stream)

def test_chain_deterministic_across_instances():
    from scripts.fragment.fragment_compiler import FragmentCompiler
    payload = _valid_vm_stream()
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
        "from tests.test_linefix_fragment_chain import _valid_vm_stream\n"
        "frags = c.compile_all(_valid_vm_stream())\n"
        "print(json.dumps([base64.b64encode(f.encrypted_data).decode() for f in frags]))\n"
    )
    out = subprocess.run([sys.executable, str(enc_script)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-200:]
    import json as _json
    import base64 as _b64
    blobs = _json.loads(out.stdout.strip())
    assert len(blobs) > 1
    # decrypt in THIS process (different hash randomization) through the
    # production authenticated path: LA-550 tags are verified and
    # stripped, and the LA-548 deterministic plaintext-hash chain input
    # must reproduce identically across processes.
    from scripts.fragment.fragment_compiler import FragmentCompiler
    dec = FragmentCompiler(chain_key=b"x" * 32)
    stream = _valid_vm_stream()
    frag0_blob = _b64.b64decode(blobs[0])
    plain0 = dec.decrypt_fragment(frag0_blob, 0)
    assert plain0 == stream[:len(plain0)], \
        "cross-process decryption produced garbage -- chain not reproducible"
    # chain continuation: fragment 1 must decrypt under the deterministic
    # plaintext-hash chain state of fragment 0.
    import hashlib as _hl
    chain1 = _hl.sha256(plain0).digest()[:8]
    plain1 = dec.decrypt_fragment(
        _b64.b64decode(blobs[1]), 1, prev_output=chain1)
    assert plain1 == stream[len(plain0):len(plain0) + len(plain1)]


def test_tamper_breaks_chain():
    """Positive security property: reordering breaks decryption."""
    from scripts.fragment.fragment_compiler import (
        FragmentCompiler, derive_fragment_key, aes_ctr_encrypt_fragment)
    c = FragmentCompiler(chain_key=b"y" * 32)
    frags = c.compile_all(_valid_vm_stream())
    assert len(frags) >= 2, \
        "test requires multiple fragments -- input sizing regression"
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
