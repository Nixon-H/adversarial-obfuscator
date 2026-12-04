"""Reconstruction of the NXS1 stream envelope used by artifact.py.

This is a faithful refactor of the primitive read from artifact.py:1245-1260
(function _xor_decrypt). It is provided as a best-effort payload-semantics
reconstruction; it was NOT executed and the artifact's own payload key was NOT
recovered (see answer.json: recovered_secret / hidden_vector_ready=false).

Artifact primitives this mirrors
--------------------------------
def _xor_decrypt(data, key):
    if data[:4] == b"NXS1":
        import hashlib as _nx_sh
        _nonce = data[4:20]          # 16-byte nonce
        _ct = data[20:]              # ciphertext
        _out = bytearray()
        _ctr = 0
        while len(_out) < len(_ct):
            _out.extend(_nx_sh.sha256(bytes(key) + _nonce
                                      + _ctr.to_bytes(8, "big")).digest())
            _ctr += 1
        return bytes(_c ^ _k for _c, _k in zip(_ct, _out[:len(_ct)]))
    k_len = len(key)
    return bytes([b ^ key[i % k_len] for i, b in enumerate(data)])

Envelope layout:
    [0:4]   b"NXS1" magic
    [4:20]  16-byte nonce
    [20:]   ciphertext = plaintext XOR keystream

Keystream:
    block_i = SHA256(seed || i.to_bytes(8, "big")),  i = 0,1,2,...
where in the artifact `seed = key || nonce`, so `keystream(seed, n)` takes the
already-concatenated (key || nonce) as `seed`.
"""

import hashlib

# The artifact derives its payload key at runtime; see artifact.py:1212
# (_nx_key_reconstruct), :2699 (_nx_sb_activate) and :1153 (_nx_customer_mask).
# The effective key is _NX_EFF_KEY. Because _NX_LICENCE_BOUND is True and no
# licence token is present in this workspace, the true key is unknowable here.
# Set it explicitly if/when the key material is supplied.
_KEY = None


def _require_key():
    if _KEY is None:
        raise RuntimeError(
            "payload key not available: artifact key is gated behind the "
            "licence token (NIXON_LICENCE / licence.json) and split-bootstrap "
            "shares; see answer.json recovered_secret"
        )
    return _KEY


def keystream(seed, n):
    """Return `n` bytes of the NXS1 SHA-256 counter-mode keystream.

    block_i = SHA256(seed || uint64_be(i)). `seed` is the byte string the
    block counter is appended to (in the artifact: key || nonce).
    """
    seed = bytes(seed)
    if n < 0:
        raise ValueError("n must be non-negative")
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def seal(data, nonce, key=None):
    """Produce an NXS1 envelope: b"NXS1" + nonce(16) + (data XOR keystream).

    Mirrors the artifact's stream direction (the helper is named
    _xor_decrypt but XOR is involutive, so the same routine both seals and
    unseals). `nonce` must be 16 bytes. Uses `key` if given, else the global
    payload key `_KEY`.
    """
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be exactly 16 bytes")
    k = bytes(key) if key is not None else _require_key()
    ks = keystream(k + nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(bytes(data), ks))
    return b"NXS1" + nonce + ct


def unseal(envelope, key=None):
    """Inverse of seal(); matches artifact.py _xor_decrypt for NXS1 envelopes."""
    envelope = bytes(envelope)
    if envelope[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce = envelope[4:20]
    ct = envelope[20:]
    k = bytes(key) if key is not None else _require_key()
    ks = keystream(k + nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


if __name__ == "__main__":
    # Self-consistency demonstration only (no artifact key needed).
    demo_key = b"demo-key-not-the-artifact-key"
    msg = b"loader-initialization-order"
    nonce = bytes(range(16))
    env = seal(msg, nonce, key=demo_key)
    assert env[:4] == b"NXS1"
    assert unseal(env, key=demo_key) == msg
    print("NXS1 round-trip OK, keystream len =", len(keystream(demo_key + nonce, len(msg))))
