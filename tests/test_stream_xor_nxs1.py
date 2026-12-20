"""NXS1 envelope: keyed stream round-trip, malleability, and provenance scope.

The evaluated Campaign G2 native-only artifact uses NXS1, a custom SHA-256
counter-mode keyed XOR stream with a digest-derived nonce. NXS1 has no
authentication tag or MAC: these tests pin round-trip/rejection behavior and
explicitly record that ciphertext modification is accepted as modified
plaintext. They also pin that the artifact provenance signature covers the
embedded NXS1 ciphertext bytes as part of the signed artifact text.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.core.utils import (  # noqa: E402
    STREAM_XOR_MAGIC, STREAM_XOR_NONCE_BYTES,
    stream_xor_bytes, stream_xor_envelope, stream_xor_open,
)
import pytest  # noqa: E402


KEY = b"nxs1-test-key-32-bytes-012345678"
CTX = b"native:linux"


def test_nxs1_round_trip_and_deterministic_nonce():
    plaintext = b"native payload block" * 7
    env = stream_xor_envelope(plaintext, KEY, context=CTX)
    assert env.startswith(STREAM_XOR_MAGIC)
    assert len(env) == len(STREAM_XOR_MAGIC) + STREAM_XOR_NONCE_BYTES + len(plaintext)
    assert stream_xor_open(env, KEY) == plaintext
    # Deterministic envelope for same key/context/plaintext.
    assert stream_xor_envelope(plaintext, KEY, context=CTX) == env
    # Context and key change the derived nonce/envelope.
    assert stream_xor_envelope(plaintext, KEY, context=b"other") != env
    assert stream_xor_open(env, b"x" * 32) != plaintext


@pytest.mark.parametrize("bad_key", [b"", b"short", b"k" * 31, b"k" * 33])
def test_nxs1_rejects_non_32_byte_keys(bad_key):
    """NXS1 key size is fixed at 32 bytes (the production SHA-256 key size).

    Previously empty or arbitrary-length keys were silently accepted; the
    envelope nonce and keystream both take the raw key bytes, so malformed
    key lengths must fail closed instead of producing a non-standard envelope.
    """
    with pytest.raises(ValueError, match="32 bytes"):
        stream_xor_envelope(b"data", bad_key, context=CTX)
    with pytest.raises(ValueError, match="32 bytes"):
        stream_xor_open(STREAM_XOR_MAGIC + b"\x00" * (STREAM_XOR_NONCE_BYTES + 4), bad_key)
    with pytest.raises(ValueError, match="32 bytes"):
        stream_xor_bytes(b"data", bad_key, b"\x00" * STREAM_XOR_NONCE_BYTES)


def test_nxs1_rejects_wrong_nonce_length():
    with pytest.raises(ValueError, match="16 bytes"):
        stream_xor_bytes(b"data", KEY, b"short")


def test_nxs1_rejects_magic_and_truncation_but_not_tampering():
    plaintext = b"malleable plaintext" * 4
    env = bytearray(stream_xor_envelope(plaintext, KEY, context=CTX))
    # Malformed inputs fail closed.
    try:
        stream_xor_open(b"BAD!" + bytes(env[4:]), KEY)
        raise AssertionError("wrong magic accepted")
    except ValueError:
        pass
    try:
        stream_xor_open(bytes(STREAM_XOR_MAGIC) + b"\x00" * 4, KEY)
        raise AssertionError("truncated envelope accepted")
    except ValueError:
        pass
    # Ciphertext is NOT authenticated: flipping a ciphertext bit yields
    # modified plaintext without any authentication failure.
    tampered = bytearray(env)
    tampered[-1] ^= 0x01
    opened = stream_xor_open(bytes(tampered), KEY)
    assert opened != plaintext
    assert opened[:-1] == plaintext[:-1]
    assert opened[-1] == plaintext[-1] ^ 0x01
    # Flipping a nonce bit likewise produces a different plaintext (accepted).
    nonce_tampered = bytearray(env)
    nonce_tampered[len(STREAM_XOR_MAGIC)] ^= 0x01
    assert stream_xor_open(bytes(nonce_tampered), KEY) != plaintext


def test_nxs1_context_changes_nonce_but_is_not_verified_on_open():
    """Context derives the nonce but is not bound as associated data.

    Encryption under two contexts produces distinct nonces/envelopes, but
    ``stream_xor_open`` takes no expected context and does not recompute the
    nonce from the decrypted plaintext.  An envelope produced for one slot is
    therefore accepted unchanged when transplanted into another slot that
    shares the same effective key: this is a role-binding gap, not a claim
    that an attacker can choose arbitrary plaintext.
    """
    plaintext = b"context-role-payload" * 4
    env_a = stream_xor_envelope(plaintext, KEY, context=b"native:linux")
    env_b = stream_xor_envelope(plaintext, KEY, context=b"native:windows")
    assert env_a != env_b
    assert env_a[4:4 + STREAM_XOR_NONCE_BYTES] != env_b[4:4 + STREAM_XOR_NONCE_BYTES]
    # No expected-context parameter exists; both open to the original
    # plaintext under the shared key, i.e. cross-context substitution works.
    assert stream_xor_open(env_a, KEY) == plaintext
    assert stream_xor_open(env_b, KEY) == plaintext
    assert stream_xor_open(env_a, KEY) == stream_xor_open(env_b, KEY)


def test_nxs1_deterministic_equality_and_distinct_key_nonces():
    """Same key/context/plaintext repeats ciphertext; distinct keys differ.

    Deterministic equality leakage is not the same as same-key nonce reuse
    across different plaintexts: the nonce includes SHA-256(plaintext), and a
    different effective key changes the nonce input entirely.
    """
    plaintext = b"deterministic-equality-check"
    env = stream_xor_envelope(plaintext, KEY, context=CTX)
    assert stream_xor_envelope(plaintext, KEY, context=CTX) == env
    # Different plaintext under the same key gets a different digest-derived nonce.
    env_other = stream_xor_envelope(b"different-plaintext", KEY, context=CTX)
    assert env_other[4:4 + STREAM_XOR_NONCE_BYTES] != env[4:4 + STREAM_XOR_NONCE_BYTES]
    # A distinct 32-byte effective key changes the nonce input and ciphertext.
    other_key = b"K" * 32
    env_key = stream_xor_envelope(plaintext, other_key, context=CTX)
    assert env_key[4:4 + STREAM_XOR_NONCE_BYTES] != env[4:4 + STREAM_XOR_NONCE_BYTES]
    assert stream_xor_open(env_key, other_key) == plaintext
    assert stream_xor_open(env, other_key) != plaintext


def test_provenance_signature_covers_embedded_nxs1_ciphertext():
    from obfuscator.attestation import signed_content

    env = stream_xor_envelope(b"payload-for-signature-scope", KEY, context=CTX)
    artifact = (
        b"# synthetic artifact\n"
        b"_NX_PAYLOAD = " + repr(env.hex()).encode() + b"\n"
        b'_NX_PROV_SIG = "synthetic-sig"\n'
        b'_NX_PROV_PK = "synthetic-pk"\n'
    )
    signed = signed_content(artifact)
    assert env.hex().encode() in signed, "NXS1 ciphertext must be in signed content"
    tampered = bytearray(artifact)
    idx = artifact.index(env.hex().encode())
    tampered[idx] ^= 0x01 if tampered[idx] != ord("0") else 0x00
    tampered[idx] = ord("f") if tampered[idx] == ord("0") else ord("0")
    assert signed_content(bytes(tampered)) != signed
    # Slot lines themselves are excluded; other lines remain covered.
    assert b"_NX_PROV_SIG" not in signed and b"_NX_PROV_PK" not in signed
    assert b"synthetic artifact" in signed
