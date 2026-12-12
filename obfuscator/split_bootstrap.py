"""V10 kernel split-bootstrap: Shamir split key + fragmented decoder.

Closes the caveat honestly: the loader/emitted kernel bootstrap derives
key material from a **split-secret scheme** with a **fragmented decoder**
rather than a single embedded key.

.. important:: Security posture — read before relying on this mechanism

   Line audit LA-172 + LA-1577: all three shares are emitted into the
   SAME artifact and ``_nx_sb_collect`` reads all of them from that
   artifact, so against a determined reverse engineer the split still
   provides **no cryptographic key secrecy whatsoever** -- every byte
   needed for reconstruction ships in the one artifact. BUT the LA-1577
   redesign closed the independence defect: the Shamir fragments now
   carry a random mask R — never key material — and the XOR-share
   literals embed ``xor(raw_key, R)``. The artifact's decryption path
   cryptographically DEPENDS on both representations: extracting the
   shares without the fragments yields ``xor(raw_key, R)`` (useless),
   extracting the fragments without the shares yields R (equally
   useless), and tampering either representation is fatal at derivation
   or decrypt time (proven by execution in
   ``tests/test_split_bootstrap.py``). What the mechanism provides:
   the key never appears contiguously, decryption depends on two
   independent representations (neither the XOR-share half nor the
   Shamir-carried mask alone is key material), the decode path is split
   across cooperating functions, and the fragment holders are deleted
   after the single combine. The line spreading itself is cosmetic
   layout spacing, not an extraction barrier: every assignment ships in
   the same artifact, and a single regex pass can collect all five
   literals (measured in ``tests/test_linefix_split_bootstrap_spread.py``),
   so it provides no meaningful spatial separation against a static
   analyst. True
   threshold secrecy still requires externalizing at least one share
   (license server, operator-supplied key file, hardware token) — a
   deployment-architecture decision outside this module's scope.
   Consumers must not represent this mechanism as secret sharing in
   the cryptographic sense.

Split-secret scheme (build time)
--------------------------------
:func:`split_bootstrap_key` reuses the EXISTING Shamir implementation in
``scripts/dispersal/payload_dispersal.py`` (:meth:`ShamirSharing.split_secret`
/ :meth:`ShamirSharing.recover_secret`) — no reimplementation. With
``n=3, k=2`` the 32-byte bootstrap key becomes 3 shares; any 2 rebuild it.

.. important::

    ``ShamirSharing`` works over ``GF(251)``, so secret bytes >= 251 do
    NOT roundtrip (verified 2026-09-22: ~10/20 random 32-byte keys failed).
    A raw AES-style key therefore cannot be split directly. The bridge is
    :func:`_to_splittable`/:func:`_from_splittable`: the raw key is mapped to
    its 64-char ASCII hex encoding (bytes ``0-9a-f`` < 251, lossless for ANY
    key) and the *hex bytes* are what get Shamir-split. Recovery decodes hex
    back to the original key. This is documented, not hidden: every fragment
    helper carries the reason in its docstring.

Fragmented decoder (runtime)
----------------------------
The emitted runtime snippet reconstructs the random mask R via the
same Shamir combine math, consumed once by the loader's key-combine hook
at derivation time, and the decode path is
split across 3 cooperating functions so NO single function contains the
full decode path:

- ``_nx_sb_collect()`` — gathers k fragments from their separate stub
  locations; knows WHERE shares live, never the combine math.
- ``_nx_sb_combine(parts)`` — Lagrange-interpolates hex bytes at x=0 and
  hex-decodes to the raw key; knows HOW shares combine, never the
  locations or the salt. Fails closed (``ValueError``) on wrong share
  count.
- ``_nx_sb_raw_combine()`` — pre-salt raw reconstruction entry: collect
  -> combine -> wipe fragment holders -> return the raw mask bytes.
  Knows WHEN the mask materializes, never the combine math. Applies NO
  salt and caches NOTHING: the fragments carry a random mask R (never
  key material), so there is no salted end-state to cache.

.. versionchanged:: LA-1577 cryptographic independence

   The retired ``_nx_sb_activate()`` path applied the build-id salt
   itself and reconstructed the SAME effective key as the loader's
   XOR-share path -- a parallel second opinion, not a threshold. The
   decryption path did not depend on the Shamir reconstruction at all
   (LA-1577). The architecture is now independent-by-construction:
   the build Shamir-splits a random mask R and the XOR shares embed
   ``xor(raw_key, R)``. The loader's ``_nx_key_reconstruct`` xors the
   reconstructed R back in BEFORE the salt/mask chain -- the only
   ordering in which neither representation alone yields key material
   (post-mask combination provably cannot reproduce runtime-resolved
   customer/operator masks). Extracting the XOR shares without the
   fragments -- or the fragments without the shares -- produces bytes
   that cannot decrypt the payload.

Fragment placement (layout fragmentation, not a security boundary):

1. ``_NX_SB_HEAD`` — emitted with the loader head (key-material section).
2. ``_NX_SB_TRAIL`` — emitted with the section trailer (far from #1).
3. ``_NX_SB_THIRD`` — emitted in the SALT marker group (far from #2).
   The group keeps its historical marker name; the ``_NX_SB_SALT``
   literal itself is retired (LA-1577) -- the build-id salt is applied
   exactly once, inside the loader's key reconstruction, after R is
   combined back in.

Tamper-detection honesty note: generated fragments carry a keyed
consistency tag. The tag key is derived from the recombined mask itself,
so a mutated share reconstructs the wrong mask and fails the tag check
before use; malformed shares still fail at parse/length/hex validation.
This is consistency/anti-tamper evidence, not cryptographic secrecy: a
static analyst who collects every share can reconstruct the same mask and
recompute tags. True attacker-proof sharing still requires externalizing
at least one share. Any residual wrong-key output would additionally fail
downstream at authenticated decrypt time.

Between the three literal groups the emitter injects ≥ 8 filler comment
lines each, so the fragments are non-adjacent in the emitted stub. That is
cosmetic layout spacing only: it preserves distinct assignment groups and
avoids contiguous key-shaped material, but it is not analyst extraction
resistance. :func:`fragments_spread` measures the layout invariant.

Post-reconstruction wipe (del-only): after ``_nx_sb_raw_combine()``
reconstructs the mask it ``del``-etes the fragment holder
names (``_NX_SB_HEAD``/``_NX_SB_TRAIL``/``_NX_SB_THIRD``) from its namespace;
the returned mask bytes are consumed and wiped by the loader's
combine hook (``_nx_wipe`` in ``_nx_key_reconstruct``).
Honesty note: the emitted fragment literals are Python ``str`` (immutable,
interned) — they cannot be zeroed in place the way ``bytearray`` buffers
can, and scratch ``bytearray(...)`` copies of holder values would only wipe
the copy, not the holder (so holders are del-only, never copy-memset).
The wipe deletes the holder NAMES
from ``globals()`` so a post-combine ``"_NX_SB_HEAD" in ns`` reads
``False`` and the values are unreachable without a gc/referent walk.
Module-level ``str`` copies (co_consts, interning) and the immutable
``bytes`` intermediates (``_raw``, ``_key``) remain — that residual is
inherent to emitting key material as Python source and is documented here,
not hidden.

Build-time API: :func:`split_bootstrap_key`, :func:`emit_bootstrap_snippet`,
:func:`fragments_spread`, :func:`snip_markers`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.dispersal.payload_dispersal import ShamirSharing
from obfuscator.build_entropy import build_randbelow as _build_randbelow

DEFAULT_N = 3
DEFAULT_K = 2

# Marker/literal names used by the runtime snippet. Kept in one place so
# tests and the pipeline wiring can reference the same contract.
HEAD_VAR = "_NX_SB_HEAD"
TRAIL_VAR = "_NX_SB_TRAIL"
THIRD_VAR = "_NX_SB_THIRD"
COLLECT_FN = "_nx_sb_collect"
COMBINE_FN = "_nx_sb_combine"
RAW_COMBINE_FN = "_nx_sb_raw_combine"

# Marker comments delimiting the 3 fragment groups in the emitted stub.
HEAD_MARKER = "# [NX_SB_FRAG:HEAD]"
TRAIL_MARKER = "# [NX_SB_FRAG:TRAIL]"
SALT_MARKER = "# [NX_SB_FRAG:SALT]"


def _to_splittable(key: bytes) -> bytes:
    """Map raw key bytes to Shamir-safe bytes.

    ``ShamirSharing`` interpolates over ``GF(251)``: any secret byte >= 251
    is reduced mod 251 and does NOT roundtrip. The raw bootstrap key is
    arbitrary bytes (e.g. ``secrets.token_bytes(32)``), so split the
    ASCII hex encoding instead — hex chars are all < 251 and the mapping
    is a bijection for every possible key.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) == 0:
        raise ValueError("key must be non-empty bytes")
    return bytes(key).hex().encode("ascii")


def _from_splittable(blob: bytes) -> bytes:
    """Inverse of :func:`_to_splittable`: ASCII-hex bytes -> raw key."""
    try:
        return bytes.fromhex(bytes(blob).decode("ascii"))
    except Exception as e:
        raise ValueError("split-bootstrap combine produced bad hex: %s" % (e,))


def _auth_key(secret: bytes) -> bytes:
    """Derive the share-consistency key from the recombined secret."""
    return hashlib.blake2s(b"nx-sb-auth-v1" + bytes(secret)).digest()


def _share_tag(auth_key: bytes, x: int, data: bytes) -> bytes:
    """Keyed consistency tag for one indexed share (8 bytes)."""
    return hashlib.blake2s(
        b"nx-sb-share-v1" + int(x).to_bytes(4, "big") + bytes(data),
        key=bytes(auth_key), digest_size=8).digest()


def _b64_indexed(share: tuple, auth_key: bytes | None = None) -> str:
    """Encode one ``(x, share_bytes)`` pair as tagged indexed text.

    Tagged form is ``"xT:base64(share || tag8)"``. The tag travels inside
    the base64 body so the historical two-field shape remains parseable by
    existing fragment-manipulation tooling; the ``T`` x-marker selects the
    authenticated layout.
    """
    x, data = share
    payload = bytes(data)
    xs = str(int(x))
    if auth_key is not None:
        payload += _share_tag(auth_key, int(x), payload)
        xs += "T"
    return "%s:%s" % (xs, base64.b64encode(payload).decode("ascii"))


def _parse_indexed_parts(text: str) -> tuple:
    """Parse indexed text to ``(x, share_bytes, tag_hex|None)``."""
    try:
        fields = str(text).split(":")
        if len(fields) != 2:
            raise ValueError("expected x[T]:base64")
        xs, b64 = fields
        tagged = xs.endswith("T")
        if tagged:
            xs = xs[:-1]
        x = int(xs)
        raw = base64.b64decode(b64)
        if not tagged:
            return (x, raw, None)
        if len(raw) < 9:
            raise ValueError("tagged share too short")
        return (x, raw[:-8], raw[-8:].hex())
    except Exception as e:
        raise ValueError("bad split-bootstrap fragment: %s" % (e,))


def _parse_indexed(text: str) -> tuple:
    """Parse one fragment back to ``(x, share_bytes)`` (compat helper)."""
    x, data, _tag = _parse_indexed_parts(text)
    return (x, data)


def split_bootstrap_key(key: bytes, n: int = DEFAULT_N,
                        k: int = DEFAULT_K) -> dict:
    """Split ``key`` into ``n`` fragments with threshold ``k``.

    Uses the EXISTING :meth:`ShamirSharing.split_secret` API (build-time
    dispersal; never reimplemented here). The raw key is first mapped via
    :func:`_to_splittable` because ``ShamirSharing`` is ``GF(251)`` and
    cannot roundtrip bytes >= 251.

    Returns ``{"fragments": [str, ...], "k": int, "n": int}`` where each
    fragment is ``"x:base64\"`` text (the x-coordinate travels with the
    share so the runtime combiner needs no out-of-band index table).
    """
    if k < 2:
        raise ValueError("threshold k must be >= 2 (ShamirSharing floor)")
    if k > n:
        raise ValueError("threshold k cannot exceed n")
    splittable = _to_splittable(key)
    shares = ShamirSharing.split_secret(
        splittable, n, k,
        randbelow=lambda upper: _build_randbelow(
            "split-bootstrap.shamir-coefficients", upper))
    if len(shares) != n:
        raise ValueError("ShamirSharing returned %d shares, expected %d"
                         % (len(shares), n))
    auth = _auth_key(key)
    return {"fragments": [_b64_indexed(s, auth) for s in shares], "k": int(k),
            "n": int(n)}


def recover_bootstrap_key(fragments, k: int) -> bytes:
    """Recombine ``fragments`` (``\"x:base64\"`` text) via the existing API.

    Fails closed: fewer than ``k`` fragments -> ``ValueError`` (raised by
    :meth:`ShamirSharing.recover_secret`); malformed/tampered fragments ->
    ``ValueError`` from parsing, length checks, consistency-tag mismatch, or hex decoding.
    """
    frags = list(fragments or [])
    if len(frags) < int(k):
        raise ValueError("Not enough shares: need %d, got %d"
                         % (int(k), len(frags)))
    parsed = [_parse_indexed_parts(f) for f in frags[:int(k)]]
    shares = [(x, d) for x, d, _tag in parsed]
    lens = {len(d) for _, d in shares}
    if len(lens) != 1:
        raise ValueError("share length mismatch")
    raw = ShamirSharing.recover_secret(shares, int(k))
    secret = _from_splittable(raw)
    auth = _auth_key(secret)
    for x, data, tag in parsed:
        if tag is not None and not hmac.compare_digest(
                _share_tag(auth, x, data).hex(), tag):
            raise ValueError("split-bootstrap share consistency check failed")
    return secret


def _lit(text: str) -> str:
    """Render fragment text as a safe double-quoted Python literal.

    Fragments are ``[0-9]:[A-Za-z0-9+/=]`` — no quotes or backslashes by
    construction; assert that so the emitted stub cannot break out.
    """
    if '"' in text or "\\" in text or "\n" in text:
        raise ValueError("fragment contains unsafe characters")
    return '"%s"' % (text,)


_FILLER = (
    "# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --\n"
)


def emit_bootstrap_snippet(fragments, k: int,
                           build_id: str = "nx-sb") -> str:  # noqa: ARG001 -- build_id retained for API compatibility; the salt-binding role is retired (LA-1577)
    """Return the runtime fragmented-decoder snippet for the stub.

    ``fragments`` is the 3-element list from :func:`split_bootstrap_key`
    (``k=2`` default). Placement in the emitted stub:

    - HEAD group (loader head): the first fragment literal.
    - TRAIL group (section trailer): the second fragment literal, ≥8 pad
      lines after HEAD so the two literals are non-adjacent as a layout
      invariant (cosmetic spacing, not extraction resistance).
    - SALT group: the third fragment literal under the SALT marker,
      again ≥8 pad lines after TRAIL. The group keeps its historical
      marker name; the ``_NX_SB_SALT`` literal is retired (LA-1577).

    Decoder fragmentation (no single function holds the full decode path):

    - ``_nx_sb_collect()`` — locations only (reads the 3 groups).
    - ``_nx_sb_combine(parts)`` — math only (Lagrange at x=0 + hex
      decode). Fails closed on wrong share count / bad hex.
    - ``_nx_sb_raw_combine()`` — pre-salt raw reconstruction entry;
      wipes fragment holders afterwards; no cache, no salt (LA-1577).
    """
    frags = list(fragments or [])
    if len(frags) != 3:
        raise ValueError("need exactly 3 fragments, got %d" % len(frags))
    if int(k) != 2:
        raise ValueError("emitted snippet supports k=2 only (got %r)" % (k,))
    if not isinstance(build_id, str) or not build_id:
        raise ValueError("build_id must be a non-empty string")
    if '"' in build_id or "\\" in build_id:
        raise ValueError("build_id contains unsafe characters")
    for f in frags:
        _parse_indexed(f)  # fail fast on malformed input
        _lit(f)

    lines = []
    lines.append(HEAD_MARKER)
    lines.append("%s = %s" % (HEAD_VAR, _lit(frags[0])))
    for _ in range(8):
        lines.append(_FILLER.rstrip("\n"))
    lines.append(TRAIL_MARKER)
    lines.append("%s = %s" % (TRAIL_VAR, _lit(frags[1])))
    for _ in range(8):
        lines.append(_FILLER.rstrip("\n"))
    lines.append(SALT_MARKER)
    lines.append("%s = %s" % (THIRD_VAR, _lit(frags[2]),))
    lines.append("")
    lines.append("# _collect: locations only.")
    lines.append("def %s():" % COLLECT_FN)
    lines.append('    """Gather k fragments from separate stub locations."""')
    lines.append("    return [%s, %s, %s]" % (HEAD_VAR, TRAIL_VAR, THIRD_VAR))
    lines.append("")
    # _combine: math only. Self-contained Lagrange-over-GF(251) + hex
    # decode mirroring scripts/dispersal/payload_dispersal.py::ShamirSharing
    # (stdlib only in the emitted stub; no build-time imports allowed).
    lines.append("def %s(parts):" % COMBINE_FN)
    lines.append('    """Lagrange-interpolate hex bytes at x=0; fail closed."""')
    lines.append("    import base64 as _sb_b64")
    lines.append("    import hashlib as _sb_hash")
    lines.append("    import hmac as _sb_hmac")
    lines.append("    _PRIME = 251")
    lines.append("    if len(parts) < 2:")
    lines.append('        raise ValueError("split-bootstrap: need 2 shares, got %d" % len(parts))')
    lines.append("    _shares = []")
    lines.append("    _parsed = []")
    lines.append("    for _p in parts[:2]:")
    lines.append('        _fields = str(_p).split(":")')
    lines.append("        if len(_fields) != 2:")
    lines.append('            raise ValueError("split-bootstrap: bad fragment format")')
    lines.append("        _xs = _fields[0]")
    lines.append("        _tagged = _xs.endswith(\"T\")")
    lines.append("        if _tagged:")
    lines.append("            _xs = _xs[:-1]")
    lines.append("        _rawshare = _sb_b64.b64decode(_fields[1])")
    lines.append("        if _tagged:")
    lines.append("            if len(_rawshare) < 9:")
    lines.append('                raise ValueError("split-bootstrap: tagged share too short")')
    lines.append("            _sharebytes, _tag = _rawshare[:-8], _rawshare[-8:].hex()")
    lines.append("        else:")
    lines.append("            _sharebytes, _tag = _rawshare, None")
    lines.append("        _shares.append((int(_xs), _sharebytes))")
    lines.append("        _parsed.append((int(_xs), _sharebytes, _tag))")
    lines.append("    if len(_shares[0][1]) != len(_shares[1][1]):")
    lines.append('        raise ValueError("split-bootstrap: share length mismatch")')
    lines.append("    _out = bytearray(len(_shares[0][1]))")
    lines.append("    for _bi in range(len(_out)):")
    lines.append("        _acc = 0")
    lines.append("        for _i, (_xi, _yi_raw) in enumerate(_shares):")
    lines.append("            _yi = _yi_raw[_bi]")
    lines.append("            _num, _den = 1, 1")
    lines.append("            for _j, (_xj, _yj_raw) in enumerate(_shares):")
    lines.append("                if _i == _j:")
    lines.append("                    continue")
    lines.append("                _num = (_num * (0 - _xj)) % _PRIME")
    lines.append("                _den = (_den * (_xi - _xj)) % _PRIME")
    lines.append("            _acc = (_acc + _yi * _num * pow(_den, -1, _PRIME)) % _PRIME")
    lines.append("        _out[_bi] = _acc & 0xFF")
    lines.append("    try:")
    lines.append("        _secret = bytes.fromhex(bytes(_out).decode('ascii'))")
    lines.append("    except Exception as _e:")
    lines.append('        raise ValueError("split-bootstrap: bad combined hex (%s)" % (_e,))')
    lines.append("    _ak = _sb_hash.blake2s(b\"nx-sb-auth-v1\" + _secret).digest()")
    lines.append("    for _xi, _yi_raw, _tag in _parsed:")
    lines.append("        if _tag is None:")
    lines.append("            continue")
    lines.append("        _want = _sb_hash.blake2s(b\"nx-sb-share-v1\" + _xi.to_bytes(4, \"big\") + _yi_raw, key=_ak, digest_size=8).hexdigest()")
    lines.append("        if not _sb_hmac.compare_digest(_want, _tag):")
    lines.append('            raise ValueError("split-bootstrap: share consistency check failed")')
    lines.append("    return _secret")
    lines.append("")
    # _activate: timing + salt only (lazy first use + wipe). Applies the
    # build-id salt — xor(raw, sha256(build_id)) — the same derivation as
    # obfuscator/key_emit.py::derive_effective_key, so _activate() yields
    # the SAME effective key the hybrid loader decrypts with (BLOB_KEY).
    # _raw_combine: pre-salt raw reconstruction for the loader's key-combine
    # hook (LA-1577). collect -> combine -> wipe fragment holders -> return
    # the raw mask bytes. Unlike the retired activate path this applies NO
    # salt and caches NOTHING: the Shamir fragments carry a random mask R,
    # not key material, so there is no salted end-state to cache. The
    # loader xors R into the XOR-share reconstruction BEFORE the build-id
    # salt and customer masks apply -- the only ordering in which the two
    # representations stay cryptographically independent.
    lines.append("def %s():" % RAW_COMBINE_FN)
    lines.append('    """Pre-salt raw reconstruction: collect -> combine -> wipe.')
    lines.append("")
    lines.append("    The fragments carry the random mask R (never key material);")
    lines.append("    the loader's reconstruct hook xors R into the XOR-share half")
    lines.append("    before the salt/mask chain. Fails closed on malformed shares.")
    lines.append('    """')
    lines.append("    _parts = %s()" % COLLECT_FN)
    lines.append("    _raw = %s(_parts)" % COMBINE_FN)
    lines.append("    for _name in (%s, %s, %s):"
                 % (repr(HEAD_VAR), repr(TRAIL_VAR), repr(THIRD_VAR)))
    lines.append("        try:")
    lines.append("            del globals()[_name]")
    lines.append("        except Exception:")
    lines.append("            pass")
    lines.append("    return _raw")
    lines.append("")
    src = "\n".join(lines)
    # Build-time self-check: the emitted stub must compile (fail here,
    # not in the artifact).
    compile(src, "<split_bootstrap>", "exec")
    return src


def fragments_spread(snippet: str) -> dict:
    """Measure fragment non-adjacency as a cosmetic layout invariant.

    This metric is deliberately not a security claim: all assignments live in
    one artifact and can be collected in one static pass. It exists only to
    pin the emitter's distinct marker-group layout. Returns
    ``{"head_line", "trail_line", "third_line", "salt_line", "gap",
    "gap_head_trail", "gap_trail_third"}`` (0-based line numbers of the
    three share literals + SALT marker, and the line gaps between them).
    ``gap`` is kept as the legacy HEAD→TRAIL alias.
    """
    lines = snippet.split("\n")
    head = trail = third = salt = None
    for i, ln in enumerate(lines):
        if ln.startswith(HEAD_VAR + " ="):
            head = i
        elif ln.startswith(TRAIL_VAR + " ="):
            trail = i
        elif ln.startswith(THIRD_VAR + " ="):
            third = i
        elif SALT_MARKER in ln:
            salt = i
    if head is None or trail is None or third is None:
        raise ValueError("snippet missing fragment literals")
    gap_ht = abs(trail - head)
    gap_tt = abs(third - trail)
    return {"head_line": head, "trail_line": trail, "third_line": third,
            "salt_line": salt, "gap": gap_ht,
            "gap_head_trail": gap_ht, "gap_trail_third": gap_tt}


def snip_markers() -> dict:
    """Return the stub contract markers (for pipeline wiring + tests).

    Includes ``third_var`` (``_NX_SB_THIRD``) and the pipeline-level
    ``armed_var`` (``_NX_SPLIT_BOOTSTRAP_ARMED``) names so the
    renamer-reserve audit and the loader wiring reference the same
    contract. The retired ``BLOB_KEY_SB`` second-opinion wiring is gone
    (LA-1577): the Shamir reconstruction happens inside the loader's
    ``_nx_key_reconstruct`` combine hook.
    """
    return {"head": HEAD_MARKER, "trail": TRAIL_MARKER, "salt": SALT_MARKER,
            "head_var": HEAD_VAR, "trail_var": TRAIL_VAR,
            "third_var": THIRD_VAR,
            "collect": COLLECT_FN, "combine": COMBINE_FN,
            "raw_combine": RAW_COMBINE_FN,
            "armed_var": "_NX_SPLIT_BOOTSTRAP_ARMED",
            "flag_var": "_NX_SPLIT_BOOTSTRAP"}
