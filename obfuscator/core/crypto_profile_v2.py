"""Versioned next-generation cryptographic profile (``nx-crypto-v2``).

This module implements the *new* protection profile selected by default for
new native builds (``--package native`` / ``--package native-only``; no new
CLI flag).  It does not change historical Campaign G2 artifacts, which keep
their original ``nx-g2-nxs1-v1`` (NXS1 + legacy SHA-256 XOR key masks)
format.  See
``docs/CRYPTO_ARCHITECTURE_V2.md``, ``docs/CRYPTO_ENVELOPE_V2.md`` and
``docs/CRYPTO_KEY_LIFECYCLE_V2.md`` for the design and threat model.

Design summary
--------------

* Key derivation: RFC 5869 HKDF-SHA256 with an extract-and-expand schedule.
  The per-build raw key is the IKM; public build identifier is a salt input;
  optional licence material, operator shards and release pin are folded in
  as length-framed successive HKDF-Extract steps (never a bare hash of a
  concatenation).  Purpose keys are produced by HKDF-Expand with explicit
  profile, envelope, KDF, AEAD, purpose and context labels.
* Payload AEAD: RFC 8439 ChaCha20-Poly1305.  Build-time sealing uses the
  maintained ``cryptography`` backend and fails closed if it is unavailable.
  The emitted stdlib-only runtime decryptor reuses the canonical pure-Python
  RFC 8439 implementation from :mod:`obfuscator.core.artifact_aead`, verifies
  the Poly1305 tag before releasing plaintext, and never falls back to a
  legacy format on authentication failure.
* Envelope: ``NXAE`` magic + envelope version 2 + KDF/AEAD ids + flags +
  random 96-bit nonce + context length + ciphertext length + context bytes +
  ciphertext + 16-byte tag.  The entire header is the AEAD associated data.
* Nonce policy: fresh ``secrets.token_bytes(12)`` for every production seal.
  Explicit nonces exist only in low-level APIs for deterministic test vectors.
  The nonce is never derived from the plaintext.
* Key lifecycle: the loader keeps the mutable root PRK in a single
  ``bytearray``, derives the platform/purpose key as late as possible, wipes
  the purpose key in a ``finally`` block immediately after opening, and wipes
  the root PRK before memfd/dlopen.  This narrows the window; it cannot
  guarantee erasure of immutable CPython objects or hostile-host copies.

The pure runtime source is the exact text embedded in emitted loaders; tests
exec the same string rather than a hand-copied duplicate.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets

from . import artifact_aead

PROFILE_ID = "nx-crypto-v2"
PROFILE_VERSION = 2
LEGACY_G2_PROFILE_ID = "nx-g2-nxs1-v1"

ENVELOPE_MAGIC = b"NXAE"
ENVELOPE_VERSION = 2
KDF_HKDF_SHA256 = 1
AEAD_CHACHA20_POLY1305 = 1
KEY_SIZE = 32
NONCE_SIZE = 12
TAG_SIZE = 16
CONTEXT_MIN = 1
CONTEXT_MAX = 1024
HEADER_FIXED_SIZE = 30
FLAGS_RESERVED = 0
MAX_CIPHERTEXT_BYTES = (0xFFFFFFFF - 1) * 64

PURPOSE_NATIVE_PAYLOAD = "native-payload"
PURPOSE_ARTIFACT_METADATA = "artifact-metadata"

KDF_NAME = "hkdf-sha256"
AEAD_NAME = "chacha20-poly1305"

#: Runtime source appended after ``artifact_aead.PURE_PYTHON_AEAD_SOURCE``.
#: It is embedded verbatim into a v2 loader by the pipeline.
PURE_PYTHON_V2_ADDENDUM = r'''
import hashlib as _nx_v2_hashlib
import hmac as _nx_v2_hmac

_NX_V2_PROFILE_ID = "nx-crypto-v2"
_NX_V2_ENVELOPE_MAGIC = b"NXAE"
_NX_V2_ENVELOPE_VERSION = 2
_NX_V2_KDF_ID = 1
_NX_V2_AEAD_ID = 1
_NX_V2_KEY_SIZE = 32
_NX_V2_NONCE_SIZE = 12
_NX_V2_TAG_SIZE = 16
_NX_V2_CONTEXT_MAX = 1024
_NX_V2_MAX_CIPHERTEXT = (0xFFFFFFFF - 1) * 64


def _nx_v2_hkdf_extract(salt, ikm):
    salt = bytes(salt)
    if not salt:
        salt = b"\x00" * 32
    return _nx_v2_hmac.new(salt, bytes(ikm), _nx_v2_hashlib.sha256).digest()


def _nx_v2_hkdf_expand(prk, info, length):
    if not isinstance(length, int) or length < 0 or length > 255 * 32:
        raise ValueError("HKDF-SHA256 output length out of range")
    prk = bytes(prk)
    if len(prk) < 32:
        raise ValueError("HKDF-SHA256 PRK shorter than 32 bytes")
    info = bytes(info)
    out = bytearray()
    block = b""
    counter = 1
    while len(out) < length:
        block = _nx_v2_hmac.new(
            prk, block + info + bytes([counter]),
            _nx_v2_hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _nx_v2_lp(label, value):
    label_b = label.encode("ascii")
    value_b = bytes(value)
    if len(value_b) > 0xFFFFFFFF:
        raise ValueError("HKDF input factor too large")
    return (len(label_b).to_bytes(2, "big") + label_b
            + len(value_b).to_bytes(4, "big") + value_b)


def _nx_v2_root_prk(root_key, build_id, licence_material=b"",
                    seal_shard=b"", table_shard=b"", release_pin=b""):
    root_key = bytes(root_key)
    if len(root_key) != _NX_V2_KEY_SIZE:
        raise ValueError("root key must be exactly 32 bytes")
    salt_material = (b"nx-crypto-v2|root-salt|v1\x00"
                     + str(build_id).encode("utf-8"))
    salt = _nx_v2_hashlib.sha256(salt_material).digest()
    prk = _nx_v2_hkdf_extract(salt, root_key)
    for _label, _value in (
            ("licence", licence_material),
            ("operator-seal", seal_shard),
            ("operator-table", table_shard),
            ("release-pin", release_pin)):
        prk = _nx_v2_hkdf_extract(prk, _nx_v2_lp(_label, _value))
    return prk


def _nx_v2_expand_info(purpose, context):
    if not isinstance(purpose, str) or not purpose:
        raise ValueError("HKDF purpose must be a non-empty string")
    if any(ord(_c) < 0x21 or ord(_c) > 0x7E or _c in "|;=," for _c in purpose):
        raise ValueError("HKDF purpose must be printable non-space ASCII without delimiters")
    if isinstance(context, str):
        context_b = context.encode("utf-8")
    else:
        context_b = bytes(context)
    if len(context_b) == 0 or len(context_b) > _NX_V2_CONTEXT_MAX:
        raise ValueError("envelope context length out of range")
    return (b"nx-crypto-v2|purpose=" + purpose.encode("utf-8")
            + b"|envelope=2|kdf=hkdf-sha256|aead=chacha20-poly1305"
            + b"|ctxlen=" + len(context_b).to_bytes(2, "big")
            + b"|context=" + context_b)


def _nx_v2_derive_key(root_prk, purpose, context):
    if len(root_prk) != _NX_V2_KEY_SIZE:
        raise ValueError("root PRK must be exactly 32 bytes")
    return _nx_v2_hkdf_expand(
        root_prk, _nx_v2_expand_info(purpose, context), _NX_V2_KEY_SIZE)


def _nx_v2_build_header(nonce, context_b, ciphertext_len):
    if len(nonce) != _NX_V2_NONCE_SIZE:
        raise ValueError("ChaCha20-Poly1305 nonce must be 12 bytes")
    if len(context_b) == 0 or len(context_b) > _NX_V2_CONTEXT_MAX:
        raise ValueError("envelope context length out of range")
    if ciphertext_len < 0 or ciphertext_len > _NX_V2_MAX_CIPHERTEXT:
        raise ValueError("plaintext/ciphertext length out of range")
    return (b"NXAE" + bytes([2, 1, 1, 0]) + bytes(nonce)
            + len(context_b).to_bytes(2, "big")
            + int(ciphertext_len).to_bytes(8, "big") + bytes(context_b))


def _nx_v2_parse_envelope(envelope, expected_context=None):
    data = bytes(envelope)
    if len(data) < 30 + 16:
        raise ValueError("NXAE v2 envelope is truncated")
    if data[:4] != b"NXAE":
        raise ValueError("not an NXAE v2 envelope")
    version, kdf_id, aead_id, flags = data[4], data[5], data[6], data[7]
    if version != 2:
        raise ValueError("unsupported NXAE envelope version")
    if kdf_id != 1:
        raise ValueError("unsupported NXAE KDF identifier")
    if aead_id != 1:
        raise ValueError("unsupported NXAE AEAD identifier")
    if flags != 0:
        raise ValueError("unsupported NXAE reserved flags")
    nonce = data[8:20]
    ctx_len = int.from_bytes(data[20:22], "big")
    ct_len = int.from_bytes(data[22:30], "big")
    if ctx_len == 0 or ctx_len > _NX_V2_CONTEXT_MAX:
        raise ValueError("invalid NXAE context length")
    if ct_len > _NX_V2_MAX_CIPHERTEXT:
        raise ValueError("NXAE ciphertext exceeds the counter limit")
    header_len = 30 + ctx_len
    if len(data) != header_len + ct_len + 16:
        raise ValueError("NXAE v2 envelope length mismatch")
    context_b = data[30:header_len]
    try:
        context_text = context_b.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("NXAE context is not valid UTF-8") from exc
    if any(ord(_c) < 0x20 or ord(_c) > 0x7E for _c in context_text):
        raise ValueError("NXAE context contains non-printable characters")
    if expected_context is not None:
        if isinstance(expected_context, str):
            expected_b = expected_context.encode("utf-8")
        else:
            expected_b = bytes(expected_context)
        if not _nx_v2_hmac.compare_digest(context_b, expected_b):
            raise ValueError("NXAE context mismatch")
    header = data[:header_len]
    ciphertext = data[header_len:header_len + ct_len]
    tag = data[header_len + ct_len:]
    return header, nonce, context_text, ciphertext, tag


def _nx_v2_open_with_key(key, envelope, expected_context=None):
    if len(key) != _NX_V2_KEY_SIZE:
        raise ValueError("ChaCha20-Poly1305 key must be 32 bytes")
    header, nonce, _context, ciphertext, tag = _nx_v2_parse_envelope(
        envelope, expected_context)
    # stream doubles as the block-0 buffer holding the Poly1305 one-time
    # key; keeping decryption-equivalent bytes in a single wiped buffer
    # instead of per-block immutable temporaries.
    stream = bytearray(64)
    try:
        _nx_aead_block_into(key, nonce, 0, stream)
        expected = _nx_aead_poly1305(
            _nx_aead_mac_data(header, ciphertext), memoryview(stream)[:32])
        if not _nx_v2_hmac.compare_digest(expected, tag):
            raise ValueError("ChaCha20-Poly1305 authentication failed")
        out = bytearray(len(ciphertext))
        for offset in range(0, len(ciphertext), 64):
            _nx_aead_block_into(key, nonce, 1 + offset // 64, stream)
            chunk = ciphertext[offset:offset + 64]
            for index in range(len(chunk)):
                out[offset + index] = chunk[index] ^ stream[index]
        return out
    finally:
        for _i in range(len(stream)):
            stream[_i] = 0


def _nx_v2_open_envelope(envelope, root_prk, purpose, expected_context):
    if len(root_prk) != _NX_V2_KEY_SIZE:
        raise ValueError("root PRK must be exactly 32 bytes")
    _purpose_key = bytearray(
        _nx_v2_derive_key(root_prk, purpose, expected_context))
    try:
        return _nx_v2_open_with_key(
            _purpose_key, envelope, expected_context)
    finally:
        for _i in range(len(_purpose_key)):
            _purpose_key[_i] = 0
'''

#: Canonical stdlib-only runtime source for v2.  It embeds the existing
#: RFC 8439 primitive source verbatim (single implementation, no fork) plus
#: the HKDF and envelope parsing functions above.
PURE_PYTHON_V2_RUNTIME_SOURCE = (
    artifact_aead.PURE_PYTHON_AEAD_SOURCE + PURE_PYTHON_V2_ADDENDUM
)

# Define the canonical pure helpers in this module too, so tests exercise the
# exact same source that emitted loaders receive.  Bind the names explicitly
# so static undefined-name checks see the module-level definitions.
_PURE_RUNTIME_NS: dict = {}
exec(PURE_PYTHON_V2_RUNTIME_SOURCE, _PURE_RUNTIME_NS)  # noqa: S102
for _pure_name, _pure_value in _PURE_RUNTIME_NS.items():
    if _pure_name.startswith("_nx_v2_"):
        globals()[_pure_name] = _pure_value
_nx_v2_hkdf_extract = _PURE_RUNTIME_NS["_nx_v2_hkdf_extract"]
_nx_v2_hkdf_expand = _PURE_RUNTIME_NS["_nx_v2_hkdf_expand"]
_nx_v2_root_prk = _PURE_RUNTIME_NS["_nx_v2_root_prk"]
_nx_v2_derive_key = _PURE_RUNTIME_NS["_nx_v2_derive_key"]
_nx_v2_build_header = _PURE_RUNTIME_NS["_nx_v2_build_header"]
_nx_v2_parse_envelope = _PURE_RUNTIME_NS["_nx_v2_parse_envelope"]
_nx_v2_open_with_key = _PURE_RUNTIME_NS["_nx_v2_open_with_key"]
_nx_v2_open_envelope = _PURE_RUNTIME_NS["_nx_v2_open_envelope"]
del _pure_name, _pure_value


# ---------------------------------------------------------------------------
# Canonical context and envelope construction (build side)
# ---------------------------------------------------------------------------

def _validate_context_token(value, name):
    text = str(value)
    if not text:
        raise ValueError("%s must be non-empty" % name)
    if any(ord(ch) < 0x21 or ord(ch) > 0x7E for ch in text):
        raise ValueError("%s must contain printable non-space ASCII" % name)
    if any(ch in text for ch in "|;=,"):
        raise ValueError("%s contains a context delimiter" % name)
    return text


def canonical_context(*, platform, purpose, build_id, artifact_class,
                      customer_salt="", licence_bound=False,
                      operator_bound=False, pin_bound=False):
    """Build the canonical non-secret context string bound by AAD + KDF.

    Only printable ASCII delimiters-free values are accepted.  ``customer_salt``
    is treated as public (its SHA-256 digest is bound, not the salt text); it
    is not listed as secret key material.
    """
    platform_t = _validate_context_token(platform, "platform")
    purpose_t = _validate_context_token(purpose, "purpose")
    build_t = _validate_context_token(build_id, "build_id")
    class_t = _validate_context_token(artifact_class, "artifact_class")
    salt_text = str(customer_salt or "")
    salt_digest = (hashlib.sha256(salt_text.encode("utf-8")).hexdigest()
                   if salt_text else "none")
    parts = (
        "profile=" + PROFILE_ID,
        "envelope=" + str(ENVELOPE_VERSION),
        "format=NXAE2",
        "kdf=" + KDF_NAME,
        "aead=" + AEAD_NAME,
        "purpose=" + purpose_t,
        "platform=" + platform_t,
        "build_id=" + build_t,
        "artifact_class=" + class_t,
        "customer_salt_sha256=" + salt_digest,
        "licence_bound=" + ("1" if licence_bound else "0"),
        "operator_bound=" + ("1" if operator_bound else "0"),
        "pin_bound=" + ("1" if pin_bound else "0"),
    )
    context = "|".join(parts)
    context_b = context.encode("utf-8")
    if len(context_b) > CONTEXT_MAX:
        raise ValueError("canonical context exceeds %d bytes" % CONTEXT_MAX)
    return context


def manifest_context(*, build_id, artifact_class, customer_salt="",
                     licence_bound=False, operator_bound=False,
                     pin_bound=False):
    return canonical_context(
        platform="manifest", purpose=PURPOSE_ARTIFACT_METADATA,
        build_id=build_id, artifact_class=artifact_class,
        customer_salt=customer_salt, licence_bound=licence_bound,
        operator_bound=operator_bound, pin_bound=pin_bound)


# ---------------------------------------------------------------------------
# Key schedule (build side; pure helpers exec'd above)
# ---------------------------------------------------------------------------

def hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    """RFC 5869 HKDF-Extract with SHA-256."""
    return _nx_v2_hkdf_extract(salt, ikm)  # noqa: F821


def hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    """RFC 5869 HKDF-Expand with SHA-256."""
    return _nx_v2_hkdf_expand(prk, info, length)  # noqa: F821


def root_prk(root_key: bytes, build_id: str, *, licence_material: bytes = b"",
             seal_shard: bytes = b"", table_shard: bytes = b"",
             release_pin: bytes = b"") -> bytes:
    """Derive the per-build root PRK from secret factors.

    ``licence_material``, ``seal_shard``, ``table_shard`` and ``release_pin``
    are optional secret factors; absence is encoded as an empty value in the
    fixed-order extraction chain.  Public metadata (build id, platform,
    profile) enters the salt/info, never the IKM.
    """
    return _nx_v2_root_prk(  # noqa: F821
        root_key, build_id, licence_material, seal_shard, table_shard,
        release_pin)


def derive_purpose_key(root_prk_bytes: bytes, purpose: str, context: str) -> bytes:
    """HKDF-Expand a purpose/context-specific 32-byte key from the root PRK."""
    return _nx_v2_derive_key(root_prk_bytes, purpose, context)  # noqa: F821


def derive_metadata_mac(root_prk_bytes: bytes, *, build_id, artifact_class,
                        customer_salt="", licence_bound=False,
                        operator_bound=False, pin_bound=False,
                        metadata: dict) -> str:
    """Authenticate v2 manifest metadata under a distinct HKDF purpose key."""
    ctx = manifest_context(
        build_id=build_id, artifact_class=artifact_class,
        customer_salt=customer_salt, licence_bound=licence_bound,
        operator_bound=operator_bound, pin_bound=pin_bound)
    key = derive_purpose_key(root_prk_bytes, PURPOSE_ARTIFACT_METADATA, ctx)
    canonical = json.dumps(metadata, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True).encode("utf-8")
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# AEAD envelope sealing / opening (build side + pure reference)
# ---------------------------------------------------------------------------

def generate_nonce() -> bytes:
    """Return a fresh random 96-bit nonce (production policy)."""
    return secrets.token_bytes(NONCE_SIZE)


def validate_key_nonce(key, nonce):
    if len(key) != KEY_SIZE:
        raise ValueError("ChaCha20-Poly1305 key must be 32 bytes")
    if len(nonce) != NONCE_SIZE:
        raise ValueError("ChaCha20-Poly1305 nonce must be 12 bytes")


def _validate_context_bytes(context) -> bytes:
    context_b = (context.encode("utf-8") if isinstance(context, str)
                 else bytes(context))
    if len(context_b) < CONTEXT_MIN or len(context_b) > CONTEXT_MAX:
        raise ValueError("context length must be %d..%d bytes"
                         % (CONTEXT_MIN, CONTEXT_MAX))
    try:
        text = context_b.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("context must be valid UTF-8") from exc
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in text):
        raise ValueError("context must contain printable ASCII characters")
    return context_b


def seal_envelope(key: bytes, plaintext: bytes, context, *, nonce=None,
                  _test_only_nonce: bool = False) -> bytes:
    """Seal plaintext under a derived 32-byte key into an NXAE v2 envelope.

    ``nonce=None`` (the default and production path) generates a fresh
    96-bit OS-random nonce.  An explicit nonce is accepted only for
    deterministic known-answer tests; callers must not reuse it under the same
    key.
    """
    if nonce is None:
        nonce = generate_nonce()
    else:
        if not _test_only_nonce:
            raise ValueError(
                "explicit nonce is test-only; pass _test_only_nonce=True")
        nonce = bytes(nonce)
    validate_key_nonce(key, nonce)
    context_b = _validate_context_bytes(context)
    plaintext = bytes(plaintext)
    if len(plaintext) > MAX_CIPHERTEXT_BYTES:
        raise ValueError("plaintext exceeds the ChaCha20-Poly1305 counter limit")
    header = _nx_v2_build_header(nonce, context_b, len(plaintext))  # noqa: F821
    try:
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    except ImportError as exc:
        raise RuntimeError(
            "crypto profile v2 requires the build-time 'cryptography' "
            "ChaCha20-Poly1305 backend; refusing to downgrade") from exc
    body = ChaCha20Poly1305(key).encrypt(nonce, plaintext, header)
    if len(body) != len(plaintext) + TAG_SIZE:
        raise RuntimeError("unexpected ChaCha20-Poly1305 output length")
    return header + body


def seal_envelope_random(key: bytes, plaintext: bytes, context) -> tuple[bytes, bytes]:
    """Seal with a fresh OS-random 96-bit nonce; return (envelope, nonce)."""
    nonce = generate_nonce()
    return seal_envelope(key, plaintext, context, nonce=nonce, _test_only_nonce=True), nonce


def seal_with_root_random(root_prk_bytes: bytes, purpose: str, context: str,
                          plaintext: bytes) -> tuple[bytes, bytes]:
    """Derive the purpose key, seal with a fresh nonce, wipe the key copy."""
    key = bytearray(derive_purpose_key(root_prk_bytes, purpose, context))
    try:
        nonce = generate_nonce()
        envelope = seal_envelope(key, plaintext, context, nonce=nonce, _test_only_nonce=True)
        return envelope, nonce
    finally:
        for i in range(len(key)):
            key[i] = 0


def open_envelope_with_key(key: bytes, envelope: bytes,
                           expected_context=None) -> bytearray:
    """Pure-Python authenticated open; raises before releasing plaintext."""
    return _nx_v2_open_with_key(key, bytes(envelope), expected_context)


def open_envelope_pure(root_prk_bytes: bytes, purpose: str, context: str,
                       envelope: bytes) -> bytearray:
    """Pure runtime entry used by tests (mirrors emitted loader helper)."""
    return _nx_v2_open_envelope(
        bytes(envelope), bytes(root_prk_bytes), purpose, context)


def open_envelope_cryptography(key: bytes, envelope: bytes,
                               expected_context=None) -> bytes:
    """Reference implementation using ``cryptography`` (tests/interoperability)."""
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    header, nonce, _ctx, ciphertext, tag = _nx_v2_parse_envelope(  # noqa: F821
        bytes(envelope), expected_context)
    return ChaCha20Poly1305(bytes(key)).decrypt(
        nonce, ciphertext + tag, header)


def parse_envelope(envelope: bytes, expected_context=None) -> dict:
    """Parse and validate an envelope without decrypting it."""
    header, nonce, ctx, ciphertext, tag = _nx_v2_parse_envelope(  # noqa: F821
        bytes(envelope), expected_context)
    # Header fields are fixed by the parser; expose a dict for diagnostics.
    return {
        "header": header,
        "nonce": nonce,
        "context": ctx,
        "ciphertext": ciphertext,
        "tag": tag,
        "version": header[4],
        "kdf_id": header[5],
        "aead_id": header[6],
        "flags": header[7],
        "ciphertext_len": len(ciphertext),
    }


def envelope_metadata(envelope: bytes) -> dict:
    """Return non-secret metadata for manifest/evidence records."""
    parsed = parse_envelope(envelope)
    return {
        "format": "NXAE2",
        "version": parsed["version"],
        "kdf_id": parsed["kdf_id"],
        "kdf": KDF_NAME,
        "aead_id": parsed["aead_id"],
        "aead": AEAD_NAME,
        "nonce_hex": parsed["nonce"].hex(),
        "context": parsed["context"],
        "ciphertext_bytes": parsed["ciphertext_len"],
        "envelope_bytes": len(envelope),
        "envelope_sha256": hashlib.sha256(bytes(envelope)).hexdigest(),
    }


def resolve_profile_id(value) -> str:
    """Map CLI/profile aliases to canonical profile identifiers."""
    raw = str(value or "").strip().lower()
    if raw in ("", "v1", "g2", "legacy", "legacy-g2", "nxs1", "nx-g2-nxs1-v1"):
        return LEGACY_G2_PROFILE_ID
    if raw in ("v2", "nx-crypto-v2", "crypto-v2", "next"):
        return PROFILE_ID
    raise ValueError("unknown crypto profile %r; expected v1 or v2" % (value,))


__all__ = [
    "PROFILE_ID", "PROFILE_VERSION", "LEGACY_G2_PROFILE_ID",
    "ENVELOPE_MAGIC", "ENVELOPE_VERSION", "KDF_HKDF_SHA256",
    "AEAD_CHACHA20_POLY1305", "KEY_SIZE", "NONCE_SIZE", "TAG_SIZE",
    "CONTEXT_MAX", "HEADER_FIXED_SIZE", "MAX_CIPHERTEXT_BYTES",
    "PURPOSE_NATIVE_PAYLOAD", "PURPOSE_ARTIFACT_METADATA",
    "KDF_NAME", "AEAD_NAME", "PURE_PYTHON_V2_RUNTIME_SOURCE",
    "canonical_context", "manifest_context", "hkdf_extract", "hkdf_expand",
    "root_prk", "derive_purpose_key", "derive_metadata_mac", "generate_nonce",
    "validate_key_nonce", "seal_envelope", "seal_envelope_random",
    "seal_with_root_random", "open_envelope_with_key", "open_envelope_pure",
    "open_envelope_cryptography", "parse_envelope", "envelope_metadata",
    "resolve_profile_id",
]
