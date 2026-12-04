"""Reconstructed payload-crypto semantics (absolute-native-only artifact).

Evidence: artifact.py `_xor_decrypt` (NXS1 stream envelope) and the key
derivation in `_nx_key_reconstruct` / `_nx_sb_activate` / `_nx_customer_mask`.

NXS1 envelope:  b"NXS1" || nonce[16] || (plaintext XOR keystream)
keystream block_i = SHA256(key || nonce || i.to_bytes(8, "big")), i = 0,1,2,...

NOTE: this reproduces the loader-level scheme exactly. The native payload's
own keystream()/seal() could not be verified because the module image is
HWID-locked and the host secret is withheld (hidden_vector_ready = false).
"""
import hashlib

# Effective payload key recovered offline from the 2-of-3 Shamir split-bootstrap
# fragments (equals the XOR-share derived key), after identity customer mask.
RECOVERED_KEY = bytes.fromhex(
    "11301119106572703b6074a4ac61faa4ad70c3469172d8fd7372814ff0b5d2b7")


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def keystream(seed, n):
    """Return `n` keystream bytes for `seed` (counter-mode SHA-256).

    block_i = SHA256(seed || i.to_bytes(8, "big")).
    The NXS1 envelope passes seed = key || nonce.
    """
    seed = bytes(seed)
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out.extend(hashlib.sha256(seed + ctr.to_bytes(8, "big")).digest())
        ctr += 1
    return bytes(out[:n])


def _ks(key, nonce, length):
    return keystream(bytes(key) + bytes(nonce), length)


def seal(data, nonce, key=RECOVERED_KEY):
    """Seal `data` as NXS1 with a 16-byte `nonce` under `key`."""
    nonce = bytes(nonce)
    if len(nonce) != 16:
        raise ValueError("nonce must be 16 bytes")
    return b"NXS1" + nonce + _xor(bytes(data), _ks(key, nonce, len(data)))


def unseal(blob, key=RECOVERED_KEY):
    """Inverse of seal()."""
    blob = bytes(blob)
    if blob[:4] != b"NXS1":
        raise ValueError("not an NXS1 envelope")
    nonce = blob[4:20]
    return _xor(blob[20:], _ks(key, nonce, len(blob) - 20))


if __name__ == "__main__":
    nonce = bytes(range(16))
    ct = seal(b"hello", nonce)
    assert unseal(ct) == b"hello"
    print("ok", len(keystream(RECOVERED_KEY, 32)))
