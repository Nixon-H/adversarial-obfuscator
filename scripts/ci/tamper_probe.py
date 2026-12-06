"""Shared syntax-preserving tamper probe with gate evidence (LA-354).

The CI tamper probes used to pass whenever the mutated copy failed to
print the expected output or exited nonzero.  That never distinguished a
deliberate integrity-gate rejection from a SyntaxError, decode failure,
missing dependency, crash, or timeout caused by corrupted bytes — almost
any corruption that merely breaks Python parsing satisfied the probe, so
the probe proved nothing about the integrity chain.

This module implements the honest probe contract:

1. The corruption is SYNTAX-PRESERVING: candidate tampered variants are
   only used when they still ``compile()`` as Python, preferring byte
   flips inside long embedded data literals (the integrity-checked
   blob regions) so execution reaches the integrity layer.  A probe
   that cannot construct such a variant reports ``no_probe`` — it does
   not silently count as enforcement.
2. PASS requires POSITIVE GATE EVIDENCE: the kill-ladder exit code (137)
   or the ladder debug reason (``nx-kill:<reason>`` on stderr, enabled
   via ``NIXON_LADDER_DEBUG=1``).  Correct output is a hard failure
   (integrity broken); any other death is ``ungated_failure`` — the
   artifact died without the gate firing, which is not enforcement
   evidence.
"""

import os
import re
import subprocess
import sys

KILL_CODE = 137
DEBUG_VAR = "NIXON_LADDER_DEBUG"
DEBUG_MARKER = "nx-kill:"

#: Long embedded data literals (hex/base64-ish string bodies) — the
#: integrity-checked blob regions of a protected artifact.
_BLOB_LITERAL = re.compile(rb"[\"']([A-Za-z0-9+/=\s]{256,})[\"']")


def _flip(data: bytes, start: int, length: int) -> bytes:
    # XOR 0x01: ASCII input stays ASCII, so corruption inside an embedded
    # string literal keeps the source parseable — exactly what the probe
    # needs, since a variant that breaks parsing never reaches the
    # integrity layer and would prove nothing (LA-354).
    out = bytearray(data)
    for i in range(start, min(start + length, len(out))):
        out[i] ^= 0x01
    return bytes(out)


def _parses(data: bytes) -> bool:
    try:
        compile(data, "<tamper-probe>", "exec")
        return True
    except Exception:
        return False


def syntax_preserving_variants(art_bytes: bytes, max_variants: int = 4):
    """Yield tampered byte strings that still parse as Python.

    Preference order: inside embedded data literals first (execution
    reaches the integrity layer with corrupted blob content), then
    mid-file positions as a fallback — every candidate is compile()
    checked, so a corruption that breaks parsing is never used.
    """
    candidates = []
    for m in _BLOB_LITERAL.finditer(art_bytes):
        span = m.group(1)
        if len(span) >= 64:
            candidates.append((m.start(1) + len(span) // 2, 32))
    mid = len(art_bytes) // 2
    for off in (mid, mid // 2, mid + mid // 2, len(art_bytes) // 4):
        candidates.append((off, 16))
    yielded = 0
    seen = set()
    for start, length in candidates:
        if yielded >= max_variants:
            break
        if start in seen or start >= len(art_bytes):
            continue
        seen.add(start)
        variant = _flip(art_bytes, start, length)
        if _parses(variant):
            yielded += 1
            yield variant


def probe_tampered_copy(art_bytes: bytes, expect: str, runenv: dict,
                        work_dir: str, timeout: int = 120):
    """Run the honest tamper probe.  Returns (status, detail) with status
    in {"enforced", "ran_correct", "ungated_failure", "no_probe"}.

    Only "enforced" is positive integrity evidence.
    """
    env = dict(runenv or {})
    env[DEBUG_VAR] = "1"
    tried = 0
    last_shape = None
    for variant in syntax_preserving_variants(art_bytes):
        tried += 1
        tpath = os.path.join(work_dir, "tampered_probe.py")
        with open(tpath, "wb") as f:
            f.write(variant)
        try:
            proc = subprocess.run(
                [sys.executable, tpath], capture_output=True, timeout=timeout,
                cwd=work_dir,
                env={k: v for k, v in env.items() if v is not None})
        except subprocess.TimeoutExpired:
            last_shape = "timeout (corrupted control flow, no gate evidence)"
            continue
        out = (proc.stdout or b"").decode("utf-8", "replace") \
            if isinstance(proc.stdout, bytes) else (proc.stdout or "")
        err = (proc.stderr or b"").decode("utf-8", "replace") \
            if isinstance(proc.stderr, bytes) else (proc.stderr or "")
        if proc.returncode == 0 and expect in out:
            return ("ran_correct",
                    "tampered copy produced correct output — integrity chain broken")
        if proc.returncode == KILL_CODE or DEBUG_MARKER in err:
            reason = ""
            for line in err.splitlines():
                if line.startswith(DEBUG_MARKER):
                    reason = " (%s)" % line.strip()
                    break
            return ("enforced",
                    "integrity gate fired: rc=%d%s" % (proc.returncode, reason))
        last_shape = "rc=%d without gate evidence" % proc.returncode
    if tried == 0:
        return ("no_probe",
                "no syntax-preserving tamper variant could be constructed — "
                "the probe cannot prove enforcement")
    return ("ungated_failure",
            "tampered copy died without the integrity gate firing: %s. "
            "A crash/syntax failure is not enforcement evidence." % last_shape)
