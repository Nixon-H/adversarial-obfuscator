"""Artifact-local TOTP access gate tests.

The emitter tests pin placement (before licence lookup and payload-key
recombination); the subprocess tests pin the user-visible contract: a valid
current-window authenticator code runs, while missing, wrong, and stale codes
fail closed before payload materialization.
"""
import base64
import json
import marshal
import os
import stat
import subprocess
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

from obfuscator.core.pipeline import (  # noqa: E402
    _ACCESS_BOOLEAN,
    _ACCESS_SPEC_FIELDS,
    _parse_unified_spec,
    generate_hybrid_loader_script,
)
from obfuscator.core.utils import fast_xor_bytes  # noqa: E402
from obfuscator.totp import TOTPError, totp_code  # noqa: E402
from obfuscator.totp_gate import (  # noqa: E402
    TOTP_CODE_ENV,
    canonical_seed,
    emit_totp_snippet,
    resolve_build_seed,
    write_totp_enrollment,
)
from tests.loader_test_utils import stamp_loader_for_subprocess  # noqa: E402

# RFC 6238 Appendix B SHA-1 seed, in its canonical base32 form.  It is test
# vector material, not an operational secret.
SEED = base64.b32encode(b"12345678901234567890").decode("ascii").rstrip("=")
_BLANKS = {"windows": "", "linux": "", "darwin": ""}
_RAW_KEY = bytes(range(32))
_MARKER = "TOTP-GATE-PAYLOAD-RAN"


def test_access_parser_registers_totp_as_a_boolean_token():
    assert _ACCESS_SPEC_FIELDS["totp"] == "totp"
    assert "totp" in _ACCESS_BOOLEAN
    assert _parse_unified_spec(
        ["totp"], _ACCESS_SPEC_FIELDS, _ACCESS_BOOLEAN, "access") == {"totp": True}


def test_resolve_build_seed_enforces_the_160_bit_floor(monkeypatch):
    assert canonical_seed(SEED) == SEED
    monkeypatch.setenv("NX_TOTP_BUILD_SEED", SEED)
    assert resolve_build_seed(None) == SEED
    short = base64.b32encode(b"too-short").decode("ascii").rstrip("=")
    monkeypatch.setenv("NX_TOTP_BUILD_SEED", short)
    with pytest.raises(TOTPError, match="160 bits"):
        resolve_build_seed(None)


def test_totp_enrollment_is_owner_only_and_contains_otpauth(tmp_path):
    path = tmp_path / "enrollment.json"
    doc = write_totp_enrollment(str(path), SEED, label="unit-test-artifact")
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded == doc
    assert loaded["secret"] == SEED
    assert loaded["otpauth_uri"].startswith("otpauth://totp/unit-test-artifact?")
    assert "algorithm=SHA1" in loaded["otpauth_uri"]
    assert "digits=6" in loaded["otpauth_uri"]
    assert "period=30" in loaded["otpauth_uri"]
    assert loaded["runtime_code_env"] == TOTP_CODE_ENV
    assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0


def test_emitted_gate_is_before_payload_key_materialization():
    src, _, _ = generate_hybrid_loader_script(
        dict(_BLANKS), b"", "11" * 32,
        identity_gate=False, self_check=False,
        totp=True, totp_seed=SEED)
    gate = src.find("_NX_TOTP_GATE = _nx_totp_gate()")
    key = src.find("BLOB_KEY = _nx_key_reconstruct()")
    licence = src.find("def _nx_licence_key()")
    fork = src.find("_NX_FORK_GUARD = _nx_fork_guard()")
    assert gate > fork > 0, "the gate runs in the protected fork child"
    assert 0 < gate < licence < key, (
        "TOTP must run before licence/key materialization, not as a post-key gate")
    assert SEED not in src, "the enrolment seed must not be plaintext-searchable"
    assert "_NX_TOTP_SEED_MASK" in src
    assert "_NX_TOTP_SEED_ENC" in src


def test_gate_is_absent_when_the_access_token_is_not_used():
    src, _, _ = generate_hybrid_loader_script(
        dict(_BLANKS), b"", "11" * 32,
        identity_gate=False, self_check=False)
    assert "_NX_TOTP_GATE" not in src
    assert "NX_TOTP_CODE" not in src


def _emit_executable_loader(tmp_path, *, totp_enabled=True):
    payload = "print(%r)\n" % _MARKER
    blob = zlib.compress(marshal.dumps(compile(payload, "<p>", "exec")))
    enc = fast_xor_bytes(blob, _RAW_KEY)
    kwargs = {
        "snapshot_off": True,
        "stdlib_verify_off": True,
    }
    if totp_enabled:
        kwargs.update({"totp": True, "totp_seed": SEED})
    src, _, _ = generate_hybrid_loader_script(
        _BLANKS, bytes(enc), _RAW_KEY.hex(), **kwargs)
    # Same probe shape as tests/test_gate_ordering.py: the explicit fallback
    # invocation is after every loader gate, so reaching it proves the gates
    # passed rather than merely being present in the text.
    src += "\n_ci_probe_out = _exec_fallback()\n"
    src = stamp_loader_for_subprocess(src)
    path = tmp_path / "loader.py"
    path.write_text(src, encoding="utf-8")
    return str(path)


def _run_loader(path, code=None):
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env.pop(TOTP_CODE_ENV, None)
    if code is not None:
        env[TOTP_CODE_ENV] = code
    return subprocess.run(
        [sys.executable, path], capture_output=True, text=True,
        stdin=subprocess.DEVNULL, timeout=300, env=env)


def _wrong_code(seed):
    now = time.time()
    accepted = {
        totp_code(seed, at=now + offset * 30)
        for offset in (-1, 0, 1)
    }
    for value in range(1000000):
        candidate = "%06d" % value
        if candidate not in accepted:
            return candidate
    raise AssertionError("no wrong six-digit code exists")


def test_valid_current_window_code_executes_the_payload(tmp_path):
    path = _emit_executable_loader(tmp_path, totp_enabled=True)
    run = _run_loader(path, totp_code(SEED))
    assert run.returncode == 0, (run.returncode, run.stdout[-500:], run.stderr[-1000:])
    assert _MARKER in run.stdout


def test_wrong_code_fails_closed_before_payload_materialization(tmp_path):
    path = _emit_executable_loader(tmp_path, totp_enabled=True)
    run = _run_loader(path, _wrong_code(SEED))
    assert run.returncode == 137, (run.returncode, run.stdout[-500:], run.stderr[-500:])
    assert _MARKER not in run.stdout + run.stderr


def test_stale_code_outside_the_one_step_window_fails_closed(tmp_path):
    path = _emit_executable_loader(tmp_path, totp_enabled=True)
    stale = totp_code(SEED, at=time.time() - 300)
    run = _run_loader(path, stale)
    assert run.returncode == 137, (run.returncode, run.stdout[-500:], run.stderr[-500:])
    assert _MARKER not in run.stdout + run.stderr


def test_missing_code_fails_closed_noninteractively(tmp_path):
    path = _emit_executable_loader(tmp_path, totp_enabled=True)
    run = _run_loader(path, None)
    assert run.returncode == 137, (run.returncode, run.stdout[-500:], run.stderr[-500:])
    assert _MARKER not in run.stdout + run.stderr


def test_unarmed_loader_needs_no_totp_code(tmp_path):
    path = _emit_executable_loader(tmp_path, totp_enabled=False)
    run = _run_loader(path, None)
    assert run.returncode == 0, (run.returncode, run.stdout[-500:], run.stderr[-1000:])
    assert _MARKER in run.stdout


def test_runtime_snippet_uses_rfc6238_window_semantics():
    # Executing the snippet with a valid code leaves the process alive; the
    # subprocess matrix above covers failure behavior.  This source-level pin
    # keeps the emitted algorithm aligned with RFC 6238 rather than a lookalike.
    src = emit_totp_snippet(SEED)
    assert "_step in (-1, 0, 1)" in src
    assert "_counter = int(float(_when) // 30)" in src
    assert "_nx_t_hl.sha1" in src
    assert "% 1000000" in src and "zfill(6)" in src
