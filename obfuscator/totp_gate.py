"""Artifact-local TOTP access gate emission and enrolment provisioning.

The gate implements the same interoperable RFC 6238 profile as
``obfuscator.totp``: base32 seed material, SHA-1, 30-second steps, six digits,
and a one-step clock-skew window.  The emitted verifier is self-contained
because shipped artifacts cannot import this package.

Scope honesty: an artifact-local TOTP gate is an access-control and
friction layer, not a server-authoritative secret boundary.  The seed is
masked rather than written as searchable base32 text, but a sufficiently
capable analyst with the artifact can extract or patch client-side checks.
That is the same fundamental limitation as every other local access gate;
the enrolment seed must still be provisioned out of band and never committed.
"""
from __future__ import annotations

import base64
import json
import os
import secrets

from obfuscator.totp import (
    TOTP_DIGITS,
    TOTP_STEP,
    TOTP_WINDOW,
    TOTPError,
    normalize_base32_secret,
    otpauth_uri,
)

#: Runtime input channel for the current authenticator code.  If it is absent
#: on an interactive terminal the emitted gate prompts with getpass; in a
#: non-interactive process absence fails closed.
TOTP_CODE_ENV = "NX_TOTP_CODE"

#: Build-time provisioning inputs.  The seed is operational secret material,
#: so it travels through the environment/files at 0600 rather than a CLI token
#: or build log.  When no seed is supplied the build mints a fresh 160-bit one.
TOTP_BUILD_SEED_ENV = "NX_TOTP_BUILD_SEED"
TOTP_ENROLLMENT_OUT_ENV = "NX_TOTP_ENROLLMENT_OUT"

#: RFC 6238 does not mandate a maximum seed length, but the interoperable
#: authenticator profile this project provisions uses at least 160 bits.
MIN_TOTP_SEED_BYTES = 20


def seed_bytes(seed: str) -> bytes:
    """Decode a canonical base32 TOTP seed, enforcing the 160-bit floor."""
    canonical = normalize_base32_secret(seed)
    raw = base64.b32decode(canonical, casefold=False)
    if len(raw) < MIN_TOTP_SEED_BYTES:
        raise TOTPError(
            "TOTP seed must decode to at least %d bytes (160 bits)"
            % MIN_TOTP_SEED_BYTES)
    return raw


def canonical_seed(seed: str) -> str:
    """Return the unpadded canonical base32 spelling after validation."""
    raw = seed_bytes(seed)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def resolve_build_seed(seed: str | None = None) -> str:
    """Resolve the artifact gate seed for one build.

    ``seed`` wins when supplied (tests and calling build tooling use this).
    Otherwise ``NX_TOTP_BUILD_SEED`` is read.  If neither exists a fresh
    160-bit seed is minted.  The return value is canonical unpadded base32.
    """
    candidate = seed if seed not in (None, "") else os.environ.get(
        TOTP_BUILD_SEED_ENV, "")
    if not candidate:
        # A minted enrolment seed is frozen into the artefact (XOR-masked in
        # the emitted gate), so under a pinned build seed it must derive from
        # the authority rather than mint fresh -- otherwise two same-seed
        # builds embed different gate secrets.  Unseeded builds keep fresh
        # minting because the authority delegates to secrets.
        import base64 as _b32
        # Counter-free form: this value's contract is "the gate seed for
        # this build", so repeated resolution (e.g. a future caller passing
        # totp_seed=None after the first resolution consumed the counter)
        # must never diverge.  Byte-identical to the first counter-mode
        # draw when seeded (both derive at counter 0); unseeded resolution
        # stays fresh per call exactly as before.
        from obfuscator.build_entropy import build_constant_bytes as _be_const
        candidate = _b32.b32encode(
            _be_const("totp-gate.enrolment-seed", 20)).decode("ascii").rstrip("=")
    return canonical_seed(candidate)


def enrollment_document(seed: str, *, label: str,
                        issuer: str = "Nixon Artifact") -> dict:
    """Build the owner-only enrolment document for one artifact seed."""
    canonical = canonical_seed(seed)
    return {
        "artifact_access_gate": "totp",
        "secret": canonical,
        "otpauth_uri": otpauth_uri(canonical, label=label, issuer=issuer),
        "runtime_code_env": TOTP_CODE_ENV,
        "profile": {
            "algorithm": "SHA1",
            "digits": TOTP_DIGITS,
            "period_seconds": TOTP_STEP,
            "accepted_window_steps": TOTP_WINDOW,
        },
        "warning": (
            "This file is the customer enrolment secret. Transfer it over a "
            "secure channel, enrol the authenticator, then delete or securely "
            "archive it. Do not commit it or place it beside distributed "
            "artifacts."
        ),
    }


def write_totp_enrollment(path: str, seed: str, *, label: str,
                          issuer: str = "Nixon Artifact") -> dict:
    """Atomically write one 0600 enrolment JSON document and return it.

    Rebuilding an artifact replaces its enrolment file: the newly written seed
    is the only one that matches the new artifact.  The temporary file is
    created with O_EXCL/0600 and renamed, so an existing symlink at ``path``
    cannot redirect the write into a victim file.
    """
    target = os.path.abspath(path)
    parent = os.path.dirname(target) or "."
    os.makedirs(parent, exist_ok=True)
    doc = enrollment_document(seed, label=label, issuer=issuer)
    tmp = target + ".tmp-" + secrets.token_hex(8)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(doc, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise
    return doc


def emit_totp_snippet(seed: str) -> str:
    """Return the self-contained runtime TOTP gate.  Must compile.

    The binary seed is XOR-masked with a fresh per-emission pad solely so the
    base32 enrolment value is not searchable as plain text in the loader.  This
    is obfuscation, not a claim of cryptographic secrecy in a client artifact.
    The verifier itself is a direct RFC 6238 SHA-1/30s/6-digit implementation
    accepting the previous, current and next time step.
    """
    raw = seed_bytes(seed)
    # The mask is frozen into the artefact beside the enciphered seed, so it
    # is build-time entropy: it must flow through the seed-aware authority
    # (seeded builds reproducible; unseeded builds unchanged because the
    # authority delegates to secrets when no build seed is configured).
    from obfuscator.build_entropy import build_bytes as _be_bytes
    mask = _be_bytes("totp-gate.seed-xor-mask", len(raw))
    enc = bytes(a ^ b for a, b in zip(raw, mask))
    from obfuscator.kill_ladder import emit_kill_snippet as _emit_kill

    src = (
        "# Artifact-local RFC 6238 TOTP access gate (SHA1/30s/6 digits, +/-1 step).\n"
        "_NX_TOTP_SEED_MASK = %r\n"
        "_NX_TOTP_SEED_ENC = %r\n"
        % (list(mask), list(enc))
        + _emit_kill()
        + "\n"
        "def _nx_totp_seed_bytes():\n"
        "    return bytes((_e ^ _NX_TOTP_SEED_MASK[_i]) for _i, _e in enumerate(_NX_TOTP_SEED_ENC))\n"
        "\n"
        "\n"
        "def _nx_totp_normalize_code(_code):\n"
        "    if not isinstance(_code, str):\n"
        "        raise ValueError('totp code must be text')\n"
        "    _compact = ''.join(_code.strip().split())\n"
        "    if len(_compact) != 6 or not _compact.isdigit():\n"
        "        raise ValueError('totp code must be six digits')\n"
        "    return _compact\n"
        "\n"
        "\n"
        "def _nx_totp_code_at(_when, _key):\n"
        "    import hashlib as _nx_t_hl\n"
        "    import hmac as _nx_t_hm\n"
        "    import struct as _nx_t_st\n"
        "    _counter = int(float(_when) // 30)\n"
        "    if _counter < 0:\n"
        "        raise ValueError('negative totp time')\n"
        "    _digest = _nx_t_hm.new(_key, _nx_t_st.pack('>Q', _counter), _nx_t_hl.sha1).digest()\n"
        "    _offset = _digest[-1] & 15\n"
        "    _value = _nx_t_st.unpack('>I', _digest[_offset:_offset + 4])[0] & 2147483647\n"
        "    return str(_value % 1000000).zfill(6)\n"
        "\n"
        "\n"
        "def _nx_totp_verify(_code, _at=None):\n"
        "    import hmac as _nx_t_hm\n"
        "    import time as _nx_t_time\n"
        "    _candidate = _nx_totp_normalize_code(_code)\n"
        "    _now = _nx_t_time.time() if _at is None else float(_at)\n"
        "    _key = _nx_totp_seed_bytes()\n"
        "    for _step in (-1, 0, 1):\n"
        "        _when = _now + (_step * 30)\n"
        "        if _when >= 0 and _nx_t_hm.compare_digest(_nx_totp_code_at(_when, _key), _candidate):\n"
        "            return True\n"
        "    return False\n"
        "\n"
        "\n"
        "def _nx_totp_read_code():\n"
        "    import os as _nx_t_os\n"
        "    import sys as _nx_t_sys\n"
        "    _code = _nx_t_os.environ.get('NX_TOTP_CODE', '')\n"
        "    if _code:\n"
        "        return _code\n"
        "    try:\n"
        "        if _nx_t_sys.stdin.isatty():\n"
        "            import getpass as _nx_t_getpass\n"
        "            return _nx_t_getpass.getpass('TOTP code: ')\n"
        "    except Exception:\n"
        "        pass\n"
        "    return ''\n"
        "\n"
        "\n"
        "def _nx_totp_gate():\n"
        "    _code = _nx_totp_read_code()\n"
        "    if not _code:\n"
        "        return 'missing'\n"
        "    try:\n"
        "        return 'ok' if _nx_totp_verify(_code) else 'invalid'\n"
        "    except Exception:\n"
        "        return 'invalid'\n"
        "\n"
        "\n"
        "_NX_TOTP_GATE = _nx_totp_gate()\n"
        "if _NX_TOTP_GATE != 'ok':\n"
        "    _nx_kill('totp-' + str(_NX_TOTP_GATE))\n"
    )
    compile(src, "<nx_totp_gate>", "exec")
    return src
