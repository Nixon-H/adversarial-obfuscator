"""LA-595: payload dictionary encoding now encrypts before encoding.

The pre-fix encoded RAW payload bytes through a dictionary embedded
in full beside the word array -- trivially reversible, zero encryption,
and NIXON_OBF_KEY was generated but never applied.  Now payload bytes
are XORed with a keystream derived from the embedded key material
before encoding; dictionary reversal yields ciphertext.
"""
import secrets
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_encryption_before_encoding():
    from scripts.generate_payload_h import _derive_keystream
    key, salt = 0x63, [secrets.randbits(8) for _ in range(16)]
    payload = b"x = 1\n" * 8
    ks = _derive_keystream(key, salt, len(payload))
    enc = bytes(p ^ k for p, k in zip(payload, ks))
    assert enc != payload, "encryption must transform the payload"
    assert bytes(c ^ k for c, k in zip(enc, ks)) == payload, \
        "round-trip must be byte-exact"


def test_dictionary_reversal_yields_ciphertext():
    from scripts.generate_payload_h import _derive_keystream, generate_dictionary
    key, salt = 0x42, [secrets.randbits(8) for _ in range(16)]
    payload = b"print(1)\n"
    ks = _derive_keystream(key, salt, len(payload))
    enc = bytes(p ^ k for p, k in zip(payload, ks))
    d = generate_dictionary()
    words = [d[b] for b in enc]
    rev = bytes(d.index(w) for w in words)
    assert rev != payload, \
        "dictionary reversal must NOT recover plaintext -- that was LA-595"
    assert rev == enc


def test_keystream_deterministic():
    from scripts.generate_payload_h import _derive_keystream
    salt = list(range(16))
    assert _derive_keystream(7, salt, 64) == _derive_keystream(7, salt, 64)
    assert _derive_keystream(7, salt, 64) != _derive_keystream(8, salt, 64)


def test_generation_validates_round_trip():
    src = open(ROOT + "/scripts/generate_payload_h.py", encoding="utf-8").read()
    assert "recovered != payload_data" in src, \
        "in-build round-trip validation must never be lost"
    assert "raise RuntimeError" in src
