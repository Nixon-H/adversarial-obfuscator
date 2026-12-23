"""Authenticated encryption helpers for packed artifact core blobs.

The artifact loader must remain stdlib-only, so the runtime decryptor is a
small pure-Python RFC 8439 ChaCha20-Poly1305 implementation.  The build side
requires the ``cryptography`` package for sealing, while tests cross-check the
embedded pure-Python implementation against that backend.

The on-artifact core format is intentionally small::

    nonce: 12 bytes, stored in the loader beside the payload key
    body:  ciphertext || 16-byte Poly1305 tag
    AAD:   b"nixon-artifact-core-v1"

The plaintext inside the AEAD is the LZMA-compressed packed payload.  This
order matters: every byte the loader later decompresses has already been
authenticated.  ``open_core_envelope_pure`` verifies the tag before decrypting
and returns no plaintext for an invalid envelope.
"""

from __future__ import annotations

# This string is the canonical stdlib-only implementation.  It is exec'ed in
# this module for tests and reused verbatim in the emitted loader template, so
# the implementation being tested is the implementation being shipped.
PURE_PYTHON_AEAD_SOURCE = r'''
import hmac as _nx_aead_hmac
import struct as _nx_aead_struct

_NX_AEAD_KEY_SIZE = 32
_NX_AEAD_NONCE_SIZE = 12
_NX_AEAD_TAG_SIZE = 16
_NX_AEAD_MASK32 = 0xFFFFFFFF
_NX_AEAD_POLY_MODULUS = (1 << 130) - 5
_NX_AEAD_POLY_R_CLAMP = 0x0FFFFFFC0FFFFFFC0FFFFFFC0FFFFFFF
NX_ARTIFACT_CORE_AAD = b"nixon-artifact-core-v1"


def _nx_aead_rotl32(value, count):
    return ((value << count) | (value >> (32 - count))) & _NX_AEAD_MASK32


def _nx_aead_quarter_round(state, a, b, c, d):
    state[a] = (state[a] + state[b]) & _NX_AEAD_MASK32
    state[d] = _nx_aead_rotl32(state[d] ^ state[a], 16)
    state[c] = (state[c] + state[d]) & _NX_AEAD_MASK32
    state[b] = _nx_aead_rotl32(state[b] ^ state[c], 12)
    state[a] = (state[a] + state[b]) & _NX_AEAD_MASK32
    state[d] = _nx_aead_rotl32(state[d] ^ state[a], 8)
    state[c] = (state[c] + state[d]) & _NX_AEAD_MASK32
    state[b] = _nx_aead_rotl32(state[b] ^ state[c], 7)


def _nx_aead_block_words(key, nonce, counter):
    initial = list(_nx_aead_struct.unpack("<4I", b"expand 32-byte k"))
    initial += list(_nx_aead_struct.unpack("<8I", key))
    initial += [counter & _NX_AEAD_MASK32]
    initial += list(_nx_aead_struct.unpack("<3I", nonce))
    state = initial[:]
    for _round in range(10):
        _nx_aead_quarter_round(state, 0, 4, 8, 12)
        _nx_aead_quarter_round(state, 1, 5, 9, 13)
        _nx_aead_quarter_round(state, 2, 6, 10, 14)
        _nx_aead_quarter_round(state, 3, 7, 11, 15)
        _nx_aead_quarter_round(state, 0, 5, 10, 15)
        _nx_aead_quarter_round(state, 1, 6, 11, 12)
        _nx_aead_quarter_round(state, 2, 7, 8, 13)
        _nx_aead_quarter_round(state, 3, 4, 9, 14)
    return [(a + b) & _NX_AEAD_MASK32 for a, b in zip(state, initial)]


def _nx_aead_block(key, nonce, counter):
    return _nx_aead_struct.pack(
        "<16I", *_nx_aead_block_words(key, nonce, counter))


def _nx_aead_block_into(key, nonce, counter, out):
    _nx_aead_struct.pack_into(
        "<16I", out, 0, *_nx_aead_block_words(key, nonce, counter))


def _nx_aead_xor_ciphertext(key, nonce, data, counter=1):
    output = bytearray(len(data))
    stream = bytearray(64)
    try:
        for offset in range(0, len(data), 64):
            _nx_aead_block_into(key, nonce, counter + offset // 64, stream)
            chunk = data[offset:offset + 64]
            for index in range(len(chunk)):
                output[offset + index] = chunk[index] ^ stream[index]
    finally:
        for index in range(64):
            stream[index] = 0
    return bytes(output)


def _nx_aead_poly1305(message, one_time_key):
    r = int.from_bytes(one_time_key[:16], "little") & _NX_AEAD_POLY_R_CLAMP
    s = int.from_bytes(one_time_key[16:], "little")
    accumulator = 0
    for offset in range(0, len(message), 16):
        block = message[offset:offset + 16]
        number = int.from_bytes(block + b"\x01", "little")
        accumulator = ((accumulator + number) * r) % _NX_AEAD_POLY_MODULUS
    return ((accumulator + s) % (1 << 128)).to_bytes(16, "little")


def _nx_aead_mac_data(aad, ciphertext):
    return (
        aad + b"\x00" * (-len(aad) % 16)
        + ciphertext + b"\x00" * (-len(ciphertext) % 16)
        + _nx_aead_struct.pack("<QQ", len(aad), len(ciphertext)))


def _nx_aead_validate(key, nonce):
    if len(key) != _NX_AEAD_KEY_SIZE:
        raise ValueError("ChaCha20-Poly1305 key must be 32 bytes")
    if len(nonce) != _NX_AEAD_NONCE_SIZE:
        raise ValueError("ChaCha20-Poly1305 nonce must be 12 bytes")


def _nx_aead_seal(key, nonce, plaintext, aad):
    _nx_aead_validate(key, nonce)
    if len(plaintext) > (0xFFFFFFFF - 1) * 64:
        raise ValueError("ChaCha20-Poly1305 plaintext exceeds the counter limit")
    poly_block = bytearray(64)
    try:
        _nx_aead_block_into(key, nonce, 0, poly_block)
        ciphertext = _nx_aead_xor_ciphertext(key, nonce, plaintext)
        tag = _nx_aead_poly1305(
            _nx_aead_mac_data(aad, ciphertext), memoryview(poly_block)[:32])
        return ciphertext + tag
    finally:
        for index in range(64):
            poly_block[index] = 0


def _nx_aead_open_envelope(key, nonce, envelope, aad):
    """Authenticate ciphertext||tag, then and only then return plaintext."""
    _nx_aead_validate(key, nonce)
    if len(envelope) < _NX_AEAD_TAG_SIZE:
        raise ValueError("ChaCha20-Poly1305 envelope is truncated")
    ciphertext = envelope[:-_NX_AEAD_TAG_SIZE]
    tag = envelope[-_NX_AEAD_TAG_SIZE:]
    if len(ciphertext) > (0xFFFFFFFF - 1) * 64:
        raise ValueError("ChaCha20-Poly1305 ciphertext exceeds the counter limit")
    poly_block = bytearray(64)
    try:
        _nx_aead_block_into(key, nonce, 0, poly_block)
        expected = _nx_aead_poly1305(
            _nx_aead_mac_data(aad, ciphertext), memoryview(poly_block)[:32])
        if not _nx_aead_hmac.compare_digest(expected, tag):
            raise ValueError("ChaCha20-Poly1305 authentication failed")
        return _nx_aead_xor_ciphertext(key, nonce, ciphertext)
    finally:
        for index in range(64):
            poly_block[index] = 0
'''

# Define the canonical helpers in this module.  They are deliberately private;
# the public functions below supply the artifact-core AAD and validation.
exec(PURE_PYTHON_AEAD_SOURCE, globals())  # noqa: S102 - canonical embedded source

CORE_AAD = NX_ARTIFACT_CORE_AAD  # noqa: F821 - exec-defined by PURE_PYTHON_AEAD_SOURCE above
CORE_NONCE_SIZE = _NX_AEAD_NONCE_SIZE  # noqa: F821 - exec-defined
CORE_TAG_SIZE = _NX_AEAD_TAG_SIZE  # noqa: F821 - exec-defined


def validate_core_key_nonce(key: bytes, nonce: bytes) -> None:
    """Validate the fixed-size artifact-core AEAD inputs."""
    _nx_aead_validate(bytes(key), bytes(nonce))  # noqa: F821 - exec-defined


def seal_core_payload_pure(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    """Pure-Python artifact-core seal, retained for cross-validation tests."""
    return _nx_aead_seal(bytes(key), bytes(nonce), bytes(plaintext), CORE_AAD)  # noqa: F821 - exec-defined


def open_core_envelope_pure(key: bytes, nonce: bytes, envelope: bytes) -> bytes:
    """Pure-Python artifact-core open; verifies before releasing plaintext."""
    return _nx_aead_open_envelope(bytes(key), bytes(nonce), bytes(envelope), CORE_AAD)  # noqa: F821 - exec-defined


def seal_core_payload(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    """Seal an artifact core with the build-time cryptography backend.

    The returned bytes are ``ciphertext || tag``.  Importantly there is no
    silent fallback here: if the build host lacks ``cryptography`` the build
    must stop rather than downgrade the artifact core to XOR.
    """
    key = bytes(key)
    nonce = bytes(nonce)
    plaintext = bytes(plaintext)
    validate_core_key_nonce(key, nonce)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    except ImportError as exc:
        raise RuntimeError(
            "artifact core ChaCha20-Poly1305 requires the build-time "
            "'cryptography' package; refusing to downgrade"
        ) from exc
    return ChaCha20Poly1305(key).encrypt(nonce, plaintext, CORE_AAD)


def open_core_envelope_cryptography(key: bytes, nonce: bytes, envelope: bytes) -> bytes:
    """Reference open through cryptography, used by tests as an oracle."""
    key = bytes(key)
    nonce = bytes(nonce)
    envelope = bytes(envelope)
    validate_core_key_nonce(key, nonce)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    except ImportError as exc:
        raise RuntimeError("cryptography is required for this reference open") from exc
    return ChaCha20Poly1305(key).decrypt(nonce, envelope, CORE_AAD)
