"""XOR-split key emission for the hybrid loader (batch 3).

The fallback ``BLOB_KEY`` must never appear as a contiguous hex literal in
emitted artifacts (trivially greppable).  Instead we emit two
base64-encoded XOR shares that reconstruct the key at runtime::

    key == b64decode(share0) XOR b64decode(share1)

plus a per-build ``_NX_BUILD_ID`` salt: the effective key is
``xor(raw_key, sha256(build_id))`` (cycled), so identical payload+key
pairs still produce different blobs/loaders on every build.

Build-time API: :func:`split_key`, :func:`derive_effective_key`,
:func:`split_seed_for_build`, :func:`emit_key_loader`.
Runtime (emitted) counterpart: the snippet from :func:`emit_key_loader`
recomputes the same derivation from the embedded ``_NX_BUILD_ID``.
"""

from __future__ import annotations

import base64
import hashlib
import os

RELEASE_PIN_BYTES = 32
RELEASE_PIN_HEX_CHARS = 64
OPERATOR_SHARD_BYTES = 32
OPERATOR_SHARD_HEX_CHARS = 64
# Sanity floor for operator shard material.  This is deliberately a weak
# structural floor (it does not replace CSPRNG generation): a uniform random
# 32-byte shard has ~32 distinct byte values and a most-common count of 1-3.
# The floor rejects obviously patterned values such as "00"*32 or "ab"*32
# while never rejecting a genuine random 32-byte shard in practice.
OPERATOR_SHARD_MIN_DISTINCT_BYTES = 8
OPERATOR_SHARD_MAX_BYTE_REPEAT = 12


def parse_release_pin_hex(pin_hex: str, *, allow_empty: bool = False) -> bytes | None:
    """Validate and decode the independent release secret.

    The release pin (F-1 stage 2/3) is a 256-bit independent operator secret
    encoded as exactly 64 ASCII hexadecimal characters.  Empty input is
    accepted only for legacy/unbound builds when ``allow_empty=True``; any
    other value that is short, long, prefixed, padded, or non-hex is refused.
    """
    if not isinstance(pin_hex, str):
        raise ValueError("release pin must be a 64-character hexadecimal string")
    if pin_hex == "":
        if allow_empty:
            return None
        raise ValueError("release pin must be exactly 64 hexadecimal characters (32 bytes)")
    if len(pin_hex) != RELEASE_PIN_HEX_CHARS:
        raise ValueError("release pin must be exactly 64 hexadecimal characters (32 bytes)")
    if any(ch not in "0123456789abcdefABCDEF" for ch in pin_hex):
        raise ValueError("release pin must contain only hexadecimal characters")
    try:
        pin_bytes = bytes.fromhex(pin_hex)
    except ValueError:
        raise ValueError("release pin must be hex-encoded bytes")
    if len(pin_bytes) != RELEASE_PIN_BYTES:
        raise ValueError("release pin must be exactly 32 bytes")
    return pin_bytes


def _signing_public_hex_from_env():
    """Return the configured artifact-signing public key hex, if available."""
    signing = (os.environ.get("NIXON_ARTEFACT_SIGN_KEY", "")
               or os.environ.get("NIXON_SIGN_KEY", ""))
    if not signing:
        return None
    try:
        from obfuscator.licensing import private_key_from_hex, public_key_hex
        return public_key_hex(private_key_from_hex(signing)).lower()
    except Exception as exc:
        # A SET but malformed signing key must fail loudly: silently
        # returning None disables the pin-independence check while the
        # operator believes it is active.
        raise ValueError(
            "NIXON_ARTEFACT_SIGN_KEY/NIXON_SIGN_KEY is set but not a "
            "valid signing key: %s" % (exc,)) from exc


def validate_release_pin_for_build(pin_hex: str) -> bytes:
    """Validate a build-time release pin and reject public signing-key reuse.

    ``NIXON_PROVENANCE_PUBKEY`` is no longer a build-time pin source (it is a
    runtime-only legacy alias; the init wizard exports the artifact signing
    public key under ``NIXON_ARTEFACT_SIGN_PUBKEY``).  As defense in depth, a
    build whose configured signing key is available rejects a pin equal to
    that signing public key's raw hex; the pin must be an independent secret.
    """
    pin_bytes = parse_release_pin_hex(pin_hex)
    signing_pub = _signing_public_hex_from_env()
    if signing_pub is not None and pin_bytes.hex().lower() == signing_pub:
        raise ValueError(
            "release pin must be independent of the artifact signing public key")
    return pin_bytes


def parse_operator_shard_hex(shard_hex: str | None, *, name: str = "operator shard",
                             allow_empty: bool = True) -> bytes | None:
    """Validate and decode an operator shard secret.

    Accepted encoding is exactly 64 ASCII hexadecimal characters (32 random
    bytes).  Empty input means "no shard supplied" and is accepted only when
    ``allow_empty=True`` (legacy unbound builds).  Whitespace, short/long
    strings, non-hex characters, and prefixed values are refused.  Callers
    derive the mask from the canonical lowercase hex text produced by
    ``bytes.hex()`` so uppercase/lowercase hex encodings are equivalent.
    """
    if shard_hex is None:
        shard_hex = ""
    if not isinstance(shard_hex, str):
        raise ValueError("%s must be exactly 64 hexadecimal characters (32 bytes)" % name)
    if shard_hex == "":
        if allow_empty:
            return None
        raise ValueError("%s must be exactly 64 hexadecimal characters (32 bytes)" % name)
    if len(shard_hex) != OPERATOR_SHARD_HEX_CHARS:
        raise ValueError("%s must be exactly 64 hexadecimal characters (32 bytes)" % name)
    if any(ch not in "0123456789abcdefABCDEF" for ch in shard_hex):
        raise ValueError("%s must contain only hexadecimal characters" % name)
    raw = bytes.fromhex(shard_hex)
    if len(raw) != OPERATOR_SHARD_BYTES:
        raise ValueError("%s must be exactly 32 bytes" % name)
    counts = {}
    for b in raw:
        counts[b] = counts.get(b, 0) + 1
    if (len(counts) < OPERATOR_SHARD_MIN_DISTINCT_BYTES
            or max(counts.values()) > OPERATOR_SHARD_MAX_BYTE_REPEAT):
        raise ValueError(
            "%s has insufficient byte diversity; generate it with a CSPRNG "
            "(e.g. `openssl rand -hex 32`)" % name)
    return raw


def _keystream(seed: bytes, length: int) -> bytes:
    """Deterministic SHA-256-CTR stream (stdlib only)."""
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hashlib.sha256(seed + counter.to_bytes(8, "big")).digest())
        counter += 1
    return bytes(out[:length])


def split_key(key: bytes, seed: bytes) -> tuple[str, str]:
    """Split ``key`` into two base64 XOR shares, deterministically from ``seed``.

    Returns ``(share0_b64, share1_b64)`` with
    ``b64decode(share0) XOR b64decode(share1) == key``.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) == 0:
        raise ValueError("key must be non-empty bytes")
    if not isinstance(seed, (bytes, bytearray)) or len(seed) == 0:
        raise ValueError("seed must be non-empty bytes")
    key = bytes(key)
    s0 = _keystream(bytes(seed), len(key))
    s1 = bytes(a ^ b for a, b in zip(key, s0))
    return (base64.b64encode(s0).decode("ascii"),
            base64.b64encode(s1).decode("ascii"))


def combine_shares(share0_b64: str, share1_b64: str) -> bytes:
    """Recombine two base64 shares (documents the runtime invariant)."""
    s0 = base64.b64decode(share0_b64)
    s1 = base64.b64decode(share1_b64)
    if len(s0) != len(s1):
        raise ValueError("share length mismatch")
    return bytes(a ^ b for a, b in zip(s0, s1))


def derive_effective_key(key: bytes, build_id: str,
                         customer_salt: str = "") -> bytes:
    """Per-build effective key: ``xor(key, sha256(build_id))`` (mask cycled).

    For keys <= 32 bytes this equals ``xor(key, sha256(build_id)[:len(key)])``.

    ``customer_salt`` adds a second, domain-separated mask
    (``sha256(b"nx-customer:" + salt)``).  It is empty by default, so the
    derivation is byte-identical to the pre-salt one unless a build is
    explicitly bound to a customer.  With a salt, two builds of the same
    payload for two customers do not share a payload key: transferring an
    artefact from one to the other does not decrypt.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) == 0:
        raise ValueError("key must be non-empty bytes")
    mask = hashlib.sha256(str(build_id).encode()).digest()
    derived = bytes(b ^ mask[i % len(mask)] for i, b in enumerate(bytes(key)))
    salt = str(customer_salt or "")
    if salt:
        if '"' in salt or "\\" in salt or "\n" in salt or "\r" in salt:
            raise ValueError("customer_salt contains unsafe characters")
        cmask = hashlib.sha256(b"nx-customer:" + salt.encode()).digest()
        derived = bytes(b ^ cmask[i % len(cmask)]
                        for i, b in enumerate(derived))
    return derived


def apply_operator_key_mask(key: bytes, seal_shard: str | None = None,
                            table_shard: str | None = None) -> bytes:
    """Bind a payload/blob key to operator-held runtime shards.

    ``NX_SEAL_SHARD`` and ``NX_TABLE_SHARD`` are deliberately not embedded in
    the artefact.  When either is present at build time the packed payload is
    sealed with this additional domain-separated mask; the emitted loader
    records that public binding fact and derives the same mask only when the
    operator exports the same shard(s) at run time.  Each supplied shard must
    be exactly 64 hexadecimal characters (32 random bytes) with a minimum
    byte-diversity sanity floor; empty means absent, and both shards are
    optional independently.  Lengths are encoded
    in the transcript so concatenated shards cannot collide.  With neither
    shard set at build time this is the identity, preserving legacy
    unsigned/unbound builds; shard variables that happen to exist only at run
    time are ignored for those unbound artefacts.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) == 0:
        raise ValueError("key must be non-empty bytes")
    seal = os.environ.get("NX_SEAL_SHARD", "") if seal_shard is None else seal_shard
    table = os.environ.get("NX_TABLE_SHARD", "") if table_shard is None else table_shard
    if seal is None:
        seal = ""
    if table is None:
        table = ""
    if not seal and not table:
        return bytes(key)
    seal_raw = parse_operator_shard_hex(seal, name="NX_SEAL_SHARD", allow_empty=True)
    table_raw = parse_operator_shard_hex(table, name="NX_TABLE_SHARD", allow_empty=True)
    # Canonical lowercase hex text in the transcript; identical to the
    # historical encoding for all lowercase-hex shards.
    seal_bytes = (seal_raw.hex() if seal_raw is not None else "").encode("ascii")
    table_bytes = (table_raw.hex() if table_raw is not None else "").encode("ascii")
    material = (
        b"nx-operator-blob:"
        + str(len(seal_bytes)).encode("ascii") + b":" + seal_bytes
        + b"|"
        + str(len(table_bytes)).encode("ascii") + b":" + table_bytes
    )
    mask = hashlib.sha256(material).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(bytes(key)))


def apply_pin_key_mask(key: bytes, pin_hex: str | None = None) -> bytes:
    """Bind a payload/blob key to the decoupled release pin (F-1 stage 3).

    The decoupled pin is an independent operator-distributed secret — only
    sha256(pin) is embedded as the execution-gate commitment.  Until this
    binding existed the pin was an execution gate ONLY: the payload key
    derivation consumed artefact shares, the build id, the licence key
    material and the operator shard, so an attacker holding licence+shard
    reimplemented the derivation offline and recovered the payload without
    ever needing the pin (demonstrated against the benchmark handoff
    artefacts 2026-12-19).  Mixing the pin into the key makes it a genuine
    cryptographic factor: licence+shard without the pin derives a wrong key
    and the blob decrypts to garbage, online or offline.

    The mask input is the hex-decoded pin bytes, domain-separated — never
    the commitment and never the pin text itself — so the artefact continues
    to embed nothing about the pin beyond the existing commitment.  Empty
    pin means unbound and is the identity, preserving non-release builds;
    the emitted artefact records only the binding FACT, not the pin.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) == 0:
        raise ValueError("key must be non-empty bytes")
    if pin_hex is None:
        # Build-time helper: only the preferred NIXON_RELEASE_PIN is a pin
        # source. The legacy NIXON_PROVENANCE_PUBKEY name is runtime-only
        # (older artefacts) and must never become build-time pin material.
        pin = str(os.environ.get("NIXON_RELEASE_PIN", "") or "")
    else:
        pin = pin_hex
    if pin is None:
        pin = ""
    if any(ch.isspace() for ch in pin):
        raise ValueError("release pin must be exactly 64 hexadecimal characters (32 bytes), without whitespace")
    if not pin:
        return bytes(key)
    pin_bytes = validate_release_pin_for_build(pin)
    mask = hashlib.sha256(b"nx-release-pin:" + pin_bytes).digest()
    return bytes(b ^ mask[i % len(mask)] for i, b in enumerate(bytes(key)))


def split_seed_for_build(build_id: str) -> bytes:
    """Deterministic split seed bound to ``build_id`` (domain-separated)."""
    return hashlib.sha256(("nx-key-split:" + str(build_id)).encode()).digest()


def emit_key_loader(share0_b64: str, share1_b64: str, build_id: str,
                    varname: str = "BLOB_KEY", customer_salt: str = "") -> str:
    """Return the runtime key-reconstruction snippet for the loader template.

    Emits base64 share literals plus the ``_NX_BUILD_ID`` salt; the loader
    recomputes ``xor(raw, sha256(build_id))`` so a tampered build id yields
    a wrong key (decrypt fails).  Share buffers are bytearrays so the
    emitted ``_nx_wipe`` can zero them after derivation.

    NOTE: this helper mirrors the key-mask phases exercised by the production
    loader template (build-id, customer/licence salt, optional operator-shard
    transcript, optional release-pin mask with the build-time ``_NX_PIN_BOUND``
    flag) for standalone tests and auditing. The production template
    additionally handles split-bootstrap ``R`` combination, memlock,
    file-based operator-secret channels, and its own probe checks; use
    ``generate_hybrid_loader_script`` for a full emitted loader.
    """
    if not isinstance(varname, str) or not varname.isidentifier():
        raise ValueError("varname must be a valid identifier")
    if not isinstance(share0_b64, str) or not share0_b64:
        raise ValueError("share0_b64 must be a non-empty string")
    if not isinstance(share1_b64, str) or not share1_b64:
        raise ValueError("share1_b64 must be a non-empty string")
    if not isinstance(build_id, str) or not build_id:
        raise ValueError("build_id must be a non-empty string")
    # b64 alphabet has no quotes/backslashes: safe inside "..." literals.
    # Newlines/CRs are rejected too: b64decode() silently ignores them,
    # but they would break the emitted "..." literal (source injection).
    decoded = []
    for chunk in (share0_b64, share1_b64):
        decoded.append(base64.b64decode(chunk, validate=True))  # fail fast on malformed shares
        if '"' in chunk or "\\" in chunk or "\n" in chunk or "\r" in chunk:
            raise ValueError("share contains unsafe characters")
    if len(decoded[0]) != len(decoded[1]):
        raise ValueError("share length mismatch")
    if '"' in build_id or "\\" in build_id or "\n" in build_id or "\r" in build_id:
        raise ValueError("build_id contains unsafe characters")
    salt = str(customer_salt or "")
    # Line audit LA-123: the salt is interpolated into a quoted literal in
    # the GENERATED Python below, exactly like build_id — it needs the same
    # validation. build_id was checked and customer_salt was not, so a
    # customer-controlled salt injected arbitrary source into the loader.
    if '"' in salt or "\\" in salt or "\n" in salt or "\r" in salt:
        raise ValueError("customer_salt contains unsafe characters")
    operator_bound = bool(
        os.environ.get("NX_SEAL_SHARD") or os.environ.get("NX_TABLE_SHARD"))
    pin_bound = bool(str(os.environ.get("NIXON_RELEASE_PIN", "") or ""))
    if pin_bound:
        validate_release_pin_for_build(
            str(os.environ.get("NIXON_RELEASE_PIN", "") or ""))
    out = (
        "_NX_BUILD_ID = \"%s\"\n" % (build_id,)
        + "_NX_CUSTOMER_SALT = \"%s\"\n" % (salt,)
        + "_NX_OPERATOR_BOUND = %s\n" % (operator_bound,)
        + "_NX_PIN_BOUND = %s\n" % (pin_bound,)
        + "_BLOB_S0 = bytearray(base64.b64decode(\"%s\"))\n" % (share0_b64,)
        + "_BLOB_S1 = bytearray(base64.b64decode(\"%s\"))\n" % (share1_b64,)
        + "_BLOB_RAW = bytearray(_a ^ _b for _a, _b in zip(_BLOB_S0, _BLOB_S1))\n"
        + "import hashlib as _nx_hk\n"
        + "_BLOB_MASK = _nx_hk.sha256(_NX_BUILD_ID.encode()).digest()\n"
        + "%s = bytes(_b ^ _BLOB_MASK[_i %% len(_BLOB_MASK)] for _i, _b in enumerate(_BLOB_RAW))\n" % (varname,)
    )
    if salt:
        out += (
            "_BLOB_CMASK = _nx_hk.sha256(b\"nx-customer:\" + _NX_CUSTOMER_SALT.encode()).digest()\n"
            "%s = bytes(_b ^ _BLOB_CMASK[_i %% len(_BLOB_CMASK)] for _i, _b in enumerate(%s))\n"
            % (varname, varname)
        )
    out += (
        "import os as _nx_os\n"
        "_nx_seal_shard = str(_nx_os.environ.get(\"NX_SEAL_SHARD\", \"\") or \"\")\n"
        "_nx_table_shard = str(_nx_os.environ.get(\"NX_TABLE_SHARD\", \"\") or \"\")\n"
        "if _NX_OPERATOR_BOUND and (_nx_seal_shard or _nx_table_shard):\n"
        "    for _nx_sh_name, _nx_sh_val in ((\"NX_SEAL_SHARD\", _nx_seal_shard), (\"NX_TABLE_SHARD\", _nx_table_shard)):\n"
        "        if _nx_sh_val:\n"
        "            if len(_nx_sh_val) != 64 or any(_nx_c not in \"0123456789abcdefABCDEF\" for _nx_c in _nx_sh_val):\n"
        "                raise ValueError(_nx_sh_name + \" must be exactly 64 hex characters (32 bytes)\")\n"
        "            _nx_sh_counts = {}\n"
        "            for _nx_b in bytes.fromhex(_nx_sh_val):\n"
        "                _nx_sh_counts[_nx_b] = _nx_sh_counts.get(_nx_b, 0) + 1\n"
        "            if len(_nx_sh_counts) < 8 or max(_nx_sh_counts.values()) > 12:\n"
        "                raise ValueError(_nx_sh_name + \" has insufficient byte diversity; generate it with a CSPRNG\")\n"
        "    _nx_seal_bytes = (bytes.fromhex(_nx_seal_shard).hex() if _nx_seal_shard else \"\").encode(\"ascii\")\n"
        "    _nx_table_bytes = (bytes.fromhex(_nx_table_shard).hex() if _nx_table_shard else \"\").encode(\"ascii\")\n"
        "    _nx_op_material = (\n"
        "        b\"nx-operator-blob:\"\n"
        "        + str(len(_nx_seal_bytes)).encode(\"ascii\") + b\":\" + _nx_seal_bytes\n"
        "        + b\"|\"\n"
        "        + str(len(_nx_table_bytes)).encode(\"ascii\") + b\":\" + _nx_table_bytes\n"
        "    )\n"
        "    _BLOB_OMASK = _nx_hk.sha256(_nx_op_material).digest()\n"
        "    %s = bytes(_b ^ _BLOB_OMASK[_i %% len(_BLOB_OMASK)] for _i, _b in enumerate(%s))\n"
        % (varname, varname)
    )
    out += (
        "if _NX_PIN_BOUND:\n"
        "    _nx_pin_hex = str(_nx_os.environ.get(\"NIXON_RELEASE_PIN\", \"\") or \"\")\n"
        "    if not _nx_pin_hex:\n"
        "        _nx_pin_hex = str(_nx_os.environ.get(\"NIXON_PROVENANCE_PUBKEY\", \"\") or \"\")\n"
        "    if (len(_nx_pin_hex) != 64 or any(_nx_c not in \"0123456789abcdefABCDEF\" for _nx_c in _nx_pin_hex)):\n"
        "        raise ValueError(\"release pin is malformed (must be exactly 64 hex characters / 32 bytes)\")\n"
        "    _nx_pin_b = bytes.fromhex(_nx_pin_hex)\n"
        "    _BLOB_PMASK = _nx_hk.sha256(b\"nx-release-pin:\" + _nx_pin_b).digest()\n"
        "    %s = bytes(_b ^ _BLOB_PMASK[_i %% len(_BLOB_PMASK)] for _i, _b in enumerate(%s))\n"
        % (varname, varname)
    )
    out += (
        "_nx_wipe(_BLOB_S0)\n"
        "_nx_wipe(_BLOB_S1)\n"
        "_nx_wipe(_BLOB_RAW)\n"
    )
    return out
