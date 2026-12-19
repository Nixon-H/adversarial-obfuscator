"""Seed-aware entropy authority for build-time key and nonce generation.

The pipeline has two distinct entropy populations:

* **runtime entropy** inside emitted artifacts (TOTP challenges, temporary
  names, remote-execution nonces, trial state).  Those draws must remain
  operating-system random; reproducibility must never reach them.
* **build-time entropy** whose bytes are embedded in the artifact (payload
  keys, pack nonces, helper-name masks, section-pack material).  When the
  operator pins ``NX_BUILD_SEED`` (or the native pipeline's existing
  ``--seed``), those bytes must be reproducible or the artifact cannot be.

This module serves only the second population.  With no configured seed it
returns real ``secrets`` entropy, so ordinary builds keep per-build
variation.  With a seed it derives bytes in SHA-512 counter mode.  Every
caller must supply a non-empty purpose string; the seed, purpose, call
counter and block counter are length-framed before hashing, so two purposes
never share a stream and two calls for one purpose never return the same
bytes by construction.

A reproducible build's keys are seed-derived.  The seed is therefore sensitive
keying material: it already pins the artifact, and anyone who knows it can
reproduce the same key schedule.  Do not publish a release-build seed.

The authority is intentionally small and dependency-free so it can be imported
before the heavy obfuscator modules.
"""

from __future__ import annotations

import hashlib
import os
import random
import secrets
import threading

_DOMAIN = b"nx-build-entropy-v1\x00"
_lock = threading.Lock()
_explicit_seed: str | None = None
_counter_seed: str | None = None
_counters: dict[str, int] = {}


def _parse_seed(value) -> str | None:
    """Canonical seed text, or None for absent/invalid input.

    NX_BUILD_SEED has always been integer-valued; non-integers are ignored
    here exactly as the historical random.seed bootstraps ignored them.
    Explicit programmatic seeds may be integers or non-empty strings.
    """
    if value is None:
        return None
    if isinstance(value, int):
        return str(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return str(int(text, 10))
    except (TypeError, ValueError):
        return None


def configure_seed(seed) -> None:
    """Configure the process build seed explicitly.

    This is the entry point for the existing ``--seed`` flag.  ``None``
    clears only the explicit override; the environment remains authoritative
    when present.  Changing the seed resets the deterministic counters.
    """
    global _explicit_seed
    parsed = _parse_seed(seed)
    with _lock:
        _explicit_seed = parsed
        _reset_counters_locked()


def configured_seed() -> str | None:
    """Return the canonical active build seed, if one is configured."""
    with _lock:
        if _explicit_seed is not None:
            return _explicit_seed
    return _parse_seed(os.environ.get("NX_BUILD_SEED"))


def seed_configured() -> bool:
    return configured_seed() is not None


def _reset_counters_locked() -> None:
    global _counter_seed
    _counters.clear()
    _counter_seed = None


def snapshot_counters() -> dict:
    """Snapshot the deterministic counter table.

    Paired with ``restore_counters`` this lets retry logic replay an
    attempt byte-for-byte: without it, a partial failure that consumed
    authority draws before raising would shift every later same-purpose
    derivation, so the artifact would depend on how many retries fired.
    """
    with _lock:
        return dict(_counters)


def restore_counters(snapshot) -> None:
    """Restore a counter table snapshot taken by ``snapshot_counters``."""
    with _lock:
        _counters.clear()
        _counters.update(snapshot)


def _next_counter(seed: str, purpose: str) -> int:
    global _counter_seed
    with _lock:
        if _counter_seed != seed:
            _counters.clear()
            _counter_seed = seed
        value = _counters.get(purpose, 0)
        _counters[purpose] = value + 1
        return value


def _validate(purpose: str, n: int) -> bytes:
    if not isinstance(purpose, str) or not purpose:
        raise ValueError("build entropy requires a non-empty domain-separation purpose")
    if not isinstance(n, int) or n < 0:
        raise ValueError("byte count must be a non-negative integer")
    return purpose.encode("utf-8")


def _derive(seed_text: str, purpose: str, n: int, counter: int) -> bytes:
    seed = seed_text.encode("utf-8")
    purpose_b = purpose.encode("utf-8")
    out = bytearray()
    block = 0
    while len(out) < n:
        h = hashlib.sha512()
        h.update(_DOMAIN)
        h.update(len(seed).to_bytes(4, "big") + seed)
        h.update(len(purpose_b).to_bytes(4, "big") + purpose_b)
        h.update(counter.to_bytes(8, "big"))
        h.update(block.to_bytes(8, "big"))
        out.extend(h.digest())
        block += 1
    return bytes(out[:n])


def build_bytes(purpose: str, n: int = 32) -> bytes:
    """Return ``n`` build-time bytes for ``purpose``.

    Seeded: deterministic SHA-512 counter-mode output.  Unseeded: fresh
    ``secrets.token_bytes`` output.  The purpose string is mandatory domain
    separation and should name the artifact consumer, not merely ``key``.
    """
    _validate(purpose, n)
    seed = configured_seed()
    if seed is None:
        return secrets.token_bytes(n)
    counter = _next_counter(seed, purpose)
    return _derive(seed, purpose, n, counter)


def build_constant_bytes(purpose: str, n: int = 32) -> bytes:
    """Return the canonical per-purpose value, with no call counter.

    Most consumers must use :func:`build_bytes` so repeated keys cannot
    collide.  This counter-free form is for values whose contract is a
    stable seed input (for example, a transform seed that several pipeline
    stages must agree on), never for independent key material.
    """
    _validate(purpose, n)
    seed = configured_seed()
    if seed is None:
        return secrets.token_bytes(n)
    return _derive(seed, purpose, n, 0)


def build_token_hex(purpose: str, n: int = 32) -> str:
    return build_bytes(purpose, n).hex()


def build_randbelow(purpose: str, upper: int) -> int:
    """Uniform deterministic randbelow when seeded; ``secrets`` otherwise."""
    if not isinstance(upper, int) or upper <= 0:
        raise ValueError("upper bound must be positive")
    if not seed_configured():
        return secrets.randbelow(upper)
    bits = max(1, upper.bit_length() + 64)
    value = int.from_bytes(build_bytes(purpose, (bits + 7) // 8), "big")
    return value % upper


def build_seed_int(purpose: str, bits: int = 32) -> int:
    """Stable integer seed for a deterministic consumer.

    Seeded builds derive this from NX_BUILD_SEED/--seed.  Unseeded builds get
    fresh entropy.  The value is intentionally counter-free so separate
    native/fallback compilations of the same payload can share one transform
    seed when the caller asks for that contract.
    """
    if bits <= 0:
        raise ValueError("bits must be positive")
    return int.from_bytes(build_constant_bytes(purpose, (bits + 7) // 8), "big") & ((1 << bits) - 1)


def build_random(purpose: str) -> random.Random:
    """A deterministic local Random seeded for one structural consumer."""
    return random.Random(build_bytes(purpose, 32))


def build_protection_level() -> int:
    """Anti-rollback ordering input for this build.

    Unseeded production builds use wall-clock nanoseconds (the caller keeps
    that behavior).  Seeded builds cannot embed the clock and remain byte
    reproducible, so derive a positive 62-bit ordering value from the seed.
    """
    value = build_seed_int("pipeline.rollback-protection-level", 62)
    return value or 1


def build_zip_datetime(purpose: str = "recursive-package.zip-entry-date"):
    """Deterministic valid ZIP timestamp derived from the configured seed.

    Unseeded packaging keeps the host filesystem metadata.  Seeded packaging
    uses this value for entries copied from files, removing mtime leakage
    without deleting the timestamp field the ZIP format requires.
    """
    raw = build_constant_bytes(purpose, 8)
    year = 1980 + raw[0] % 100  # ZIP's representable range starts at 1980.
    month = 1 + raw[1] % 12
    day = 1 + raw[2] % 28
    hour = raw[3] % 24
    minute = raw[4] % 60
    second = (raw[5] % 30) * 2  # ZIP stores seconds in two-second units.
    return (year, month, day, hour, minute, second)
