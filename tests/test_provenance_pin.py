"""Release-mode pin enforcement (review register, second pass, item 3).

Measured on a release-candidate build (docs/research §6c, build NX-RC-004):
the non-token-derived provenance check verified the signature against the
EMBEDDED key and never consulted `NIXON_PROVENANCE_PUBKEY` — so a missing
run-time pin AND a wrong pin were both ACCEPTED (rc 0). The RC acceptance
run executed the refusal matrix against the rebuilt artefact and every row
now refuses (missing pin rc 137, wrong pin rc 137, attacker re-sign rc 137
with "run-time pin does not match").

These tests pin the EMITTED LOADER SOURCE at the emit level so the fail-open
regression cannot return quietly; the runtime behaviour is measured by the
acceptance run and recorded in §6c.
"""
import os
import sys

import pytest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.attestation import emit_snippet, stamp_artefact  # noqa: E402


def test_the_non_token_check_consults_the_out_of_band_pin():
    """THE FAIL-OPEN REGRESSION, pinned at the emit level.

    The emitted check must reference the out-of-band pin variable; before
    the fix it never did, which is why a missing pin AND a wrong pin were
    both accepted on the RC build.
    """
    snippet = emit_snippet(pin_required=True)
    compile(snippet, "<check>", "exec")
    assert "NIXON_PROVENANCE_PUBKEY" in snippet, (
        "the non-token-derived check does not consult the out-of-band pin; "
        "the fail-open regression is back")
    assert "_nx_prov_pin_required = True" in snippet


def test_the_pin_gate_is_off_by_default():
    """Without the release policy the snippet keeps the old contract.

    `emit_snippet()` (no pin_required) serves every existing caller: tests
    that build loaders directly and embeddings that do not run under the
    release policy. Those keep "unsigned runs, wrong pin still checked".
    """
    snippet = emit_snippet()
    compile(snippet, "<check>", "exec")
    assert "_nx_prov_pin_required = False" in snippet


def test_the_release_policy_flags_flow_into_the_loader():
    """The build wires the SAME policy flag into the emitted check.

    NIXON_REQUIRE_PROVENANCE=1 at build time now does two things: it refuses
    an unsigned build (the pipeline gate, tested in test_failure_modes), and
    it bakes the run-time pin requirement into the loader — the acceptance
    run measured the missing-pin refusal firing at RUN time on the rebuilt
    artefact (rc 137, "release policy requires the out-of-band trust
    anchor").
    """
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "obfuscator", "core", "pipeline.py"),
        encoding="utf-8").read()
    # The pin threading reads the SAME flag the build gate reads.
    assert src.count('os.environ.get("NIXON_REQUIRE_PROVENANCE") == "1"') >= 2, (
        "the build policy flag must drive BOTH the unsigned-build refusal "
        "and the run-time pin requirement")
    assert "pin_required=_prov_pin_required" in src, (
        "the emitted check is no longer built with the pin requirement")


def test_the_pin_match_logic_is_in_the_emitted_check():
    """The pin gate is a decoupled sha256 commitment check — final form of the
    F-1 remediation. The pin is an independent operator secret, NOT the signing
    pubkey (which is public, artefact/token-extractable material); only
    sha256(pin) is embedded, so no artefact-resident value can satisfy the
    gate. Regression pins: the equality comparison against the embedded key
    must never come back, and the pin must never be used as a verification key
    (it is random secret bytes, not a pubkey)."""
    snippet = emit_snippet(pin_required=True, pin_commitment="ab" * 32)
    compile(snippet, "<check>", "exec")
    assert "bytes.fromhex" in snippet
    assert "sha256(_nx_prov_pin_b).hexdigest()" in snippet, (
        "the gate is a commitment comparison over the pin bytes")
    assert "release commitment" in snippet
    # the gate must be UNCONDITIONAL — ahead of the slots branch so stripping
    # provenance slots cannot evade it
    gate_at = snippet.find("release commitment")
    slots_at = snippet.find("if _nx_prov_pk_s and _nx_prov_sig_s:")
    assert 0 < gate_at < slots_at, (
        "the commitment gate must run before the signature-slot logic")
    # forbidden regression patterns
    assert "_nx_prov_pin_b != _nx_prov_pk_b" not in snippet, (
        "the equality comparison against the embedded key is the measured "
        "F-1 weakness — it must not come back")
    assert "_nx_prov_pin_b, _nx_prov_sig_b" not in snippet, (
        "the pin is random secret bytes, not a verification key — pin-keyed "
        "verification (stage-1 interim) is superseded by the decoupled "
        "commitment")

def test_stamp_artefact_still_round_trips_through_the_verify_path():
    """The signing side is unchanged: stamp -> signed_content -> verify.

    `stamp_artefact` takes the artefact as TEXT (measured: bytes raise
    TypeError — the same call shape the acceptance script hit first).
    """
    import base64 as b64
    import re as _re
    from obfuscator.attestation import signed_content
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey, Ed25519PublicKey)

    sk = Ed25519PrivateKey.generate()
    artefact = ("line one\n"
                '_NX_PROV_SIG = ""\n'
                '_NX_PROV_PK = ""\n'
                "line four\n")
    stamped = stamp_artefact(artefact, sk)
    stamped_text = stamped if isinstance(stamped, str) else \
        stamped.decode("utf-8")
    assert '_NX_PROV_SIG = ""' not in stamped_text, (
        "the signature slot was not filled")
    # The signed content excludes the slot lines; the verifier recomputes it.
    msg = signed_content(stamped_text.encode("utf-8"))
    sig = stamped_text.split('_NX_PROV_SIG = "')[1].split('"')[0]
    m = _re.search(r'_NX_PROV_PK = "(?:[0-9a-f]{16}: )?([A-Za-z0-9+/=]+)"',
                   stamped_text)
    pk_b = b64.b64decode(m.group(1))
    sig_b = b64.b64decode(sig)
    pub = Ed25519PublicKey.from_public_bytes(pk_b)
    pub.verify(sig_b, msg)  # raises on mismatch
    # The PK slot carries THIS key. The fingerprint PREFIX is added by the
    # pipeline's stamping step (measured: stamp_artefact writes the plain
    # base64; the prefix comes from the build), and the acceptance run
    # verified prefix-consistency on the real artefact.


# ---------------------------------------------------------------------------
# LA-1305: executable behavioral refusal matrix.
#
# The emit-level pins above keep the regression visible in source, but the
# security-critical contract is behavioral: a missing pin, a wrong pin, and
# an attacker re-sign must all REFUSE at run time, and a correct pin must
# RUN. The matrix below executes real stamped artefacts as subprocesses --
# the same shape the loader produces -- instead of delegating the runtime
# truth to a documented acceptance run.


def _write_pin_artefact(tmp_path, private_key, pin_required=True,
                        pin_commitment=""):
    """Assemble a minimal loader-shaped artefact and stamp it.

    The shape mirrors what the pipeline emits: a ``_nx_self_fail`` that dies
    the way the loader dies, the two provenance slots, the emitted check,
    then a payload epilogue that only executes when the check passes.
    """
    import os as _os
    from obfuscator.attestation import emit_snippet, stamp_artefact
    body = (
        "import sys as _sys\n"
        "def _nx_self_fail(msg):\n"
        "    _sys.stderr.write(str(msg) + '\\n')\n"
        "    _sys.stderr.flush()\n"
        "    import os as _os2\n"
        "    _os2._exit(137)\n"
        "_NX_PROV_SIG = \"\"\n"
        "_NX_PROV_PK = \"\"\n"
        + emit_snippet(pin_required=pin_required,
                       pin_commitment=pin_commitment)
        + "\nprint('ran-ok')\n"
    )
    stamped = stamp_artefact(body, private_key)
    artefact = _os.path.join(str(tmp_path), "mini_loader.py")
    with open(artefact, "w", encoding="utf-8") as fh:
        fh.write(stamped)
    return artefact


def _run_artefact(artefact, env_extra):
    import os as _os
    import subprocess as _sp
    env = dict(_os.environ)
    env.pop("NIXON_RELEASE_PIN", None)
    env.pop("NIXON_PROVENANCE_PUBKEY", None)
    env.update(env_extra)
    return _sp.run([sys.executable, artefact], capture_output=True,
                   text=True, timeout=30, env=env)


def _raw_pubkey_hex(private_key):
    from cryptography.hazmat.primitives import serialization
    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw).hex()


def test_behavioral_missing_pin_refuses(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(tmp_path, sk)
    proc = _run_artefact(artefact, {})
    assert proc.returncode != 0, (
        "missing pin must refuse, got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout
    assert "run-time pin missing" in proc.stderr, proc.stderr[-400:]


def _pin_secret():
    return "aa" * 32
def _pin_commitment_for(secret_hex):
    import hashlib as _h
    return _h.sha256(bytes.fromhex(secret_hex)).hexdigest()
def test_behavioral_wrong_pin_refuses(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk,
        pin_commitment=_pin_commitment_for(_pin_secret()))
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": "bb" * 32})
    assert proc.returncode != 0, (
        "wrong pin must refuse, got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout
    assert "release commitment" in proc.stderr, proc.stderr[-400:]
def test_behavioral_correct_pin_runs(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk,
        pin_commitment=_pin_commitment_for(_pin_secret()))
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": _pin_secret()})
    assert proc.returncode == 0, (
        "correct pin must run, rc=%d stderr=%s"
        % (proc.returncode, proc.stderr[-400:]))

def test_behavioral_attacker_resign_refuses(tmp_path):
    """Re-signing with the attacker's own key must not self-consistently pass.

    The artefact embeds sha256(victim pin) as the release commitment. The
    attacker strips the victim signature, re-stamps the artefact with their
    own keypair, and distributes it alongside their own chosen pin — a fully
    self-consistent attacker package. The commitment gate must refuse the
    attacker pin regardless of the signature state, because the pin preimage
    is not derivable from artefact material (F-1 class, behavioral pin).
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    attacker = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, attacker,
        pin_commitment=_pin_commitment_for(_pin_secret()))
    attacker_pin = "bb" * 32
    assert attacker_pin != _pin_secret()
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": attacker_pin})
    assert proc.returncode != 0, (
        "attacker re-sign must refuse, got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout
    assert "release commitment" in proc.stderr, proc.stderr[-400:]


def test_release_pin_binds_payload_key_derivation():
    """F-1 stage 3: the pin is a key-derivation factor, not only a gate.

    Before this binding, licence+shard alone reconstructed the payload key
    offline (demonstrated against the benchmark handoff artefacts, PoC in
    FINDINGS.md 2026-12-19): the attacker never needed the pin because the
    derivation consumed only artefact shares, build id, licence key
    material and seal shard.  The composition must therefore differ exactly
    when the pin differs — licence+shard with no/wrong pin derives a wrong
    key, while the shipped pin derives the sealing key.
    """
    from obfuscator.key_emit import (
        derive_effective_key, apply_operator_key_mask, apply_pin_key_mask)
    raw = bytes(range(32))
    salt = "licence-key-material-hex"
    shard = __import__('hashlib').sha256(b"provenance-test-shard").hexdigest()
    pin = "ab" * 32

    def compose(use_pin):
        return apply_pin_key_mask(
            apply_operator_key_mask(
                derive_effective_key(raw, "build-1", salt), shard, ""),
            use_pin)

    sealed = compose(pin)
    attacker_no_pin = compose("")           # licence+shard only
    attacker_wrong_pin = compose("cd" * 32)  # guessed pin
    attacker_commitment = compose(
        __import__('hashlib').sha256(bytes.fromhex(pin)).hexdigest())
    assert sealed != raw
    assert attacker_no_pin != sealed
    assert attacker_wrong_pin != sealed
    # supplying the COMMITMENT as pin must not derive the sealing key either
    assert attacker_commitment != sealed
    # unbound builds keep the legacy composition exactly (identity)
    assert compose("") == apply_operator_key_mask(
        derive_effective_key(raw, "build-1", salt), shard, "")


def test_emitted_loader_carries_pin_binding_marker():
    """The emitted loader must record and consume the pin binding."""
    import os
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    from obfuscator.core.utils import fast_xor_bytes
    import hashlib
    os.environ["NIXON_RELEASE_PIN"] = "ef" * 32
    try:
        key = hashlib.sha256(b"k").hexdigest()
        blob = fast_xor_bytes(b'x = 1\n' * 4, bytes.fromhex(key))
        src = generate_hybrid_loader_script(
            native_blobs=None, bytecode_fallback=blob, key_hex=key,
            build_id="pinbound-test-1")[0]
    finally:
        os.environ.pop("NIXON_RELEASE_PIN", None)
    assert '_NX_PIN_BOUND = "1" == "1"' in src
    assert "nx-release-pin:" in src
    assert "NIXON_RELEASE_PIN" in src
    assert "NIXON_PROVENANCE_PUBKEY" in src
    # the pin value itself must never appear in emitted source
    assert ("ef" * 32) not in src


def test_release_pin_parser_accepts_exact_32_bytes_and_rejects_bad_lengths():
    from obfuscator.key_emit import parse_release_pin_hex, apply_pin_key_mask
    good = "ab" * 32
    assert parse_release_pin_hex(good) == bytes.fromhex(good)
    assert apply_pin_key_mask(b"k" * 32, good) != b"k" * 32
    assert parse_release_pin_hex("", allow_empty=True) is None
    assert apply_pin_key_mask(b"k" * 32, "") == b"k" * 32
    with pytest.raises(ValueError):
        parse_release_pin_hex("")
    for bad in ("ab", "ab" * 8, "ab" * 16, "ab" * 31, "ab" * 33,
                "gg" * 32, "0x" + "ab" * 32, " " + "ab" * 32):
        with pytest.raises(ValueError):
            parse_release_pin_hex(bad)
        with pytest.raises(ValueError):
            apply_pin_key_mask(b"k" * 32, bad)


@pytest.mark.parametrize("bad_pin", ["ab", "ab" * 8, "ab" * 16,
                                     "ab" * 31, "ab" * 33, "zz" * 32])
def test_generated_loader_rejects_invalid_release_pin_lengths(monkeypatch, bad_pin):
    import hashlib
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    from obfuscator.core.utils import fast_xor_bytes
    monkeypatch.setenv("NIXON_RELEASE_PIN", bad_pin)
    monkeypatch.delenv("NIXON_REQUIRE_PROVENANCE", raising=False)
    key = hashlib.sha256(b"k").hexdigest()
    blob = fast_xor_bytes(b"x = 1\n" * 4, bytes.fromhex(key))
    with pytest.raises(ValueError):
        generate_hybrid_loader_script(
            native_blobs=None, bytecode_fallback=blob, key_hex=key,
            build_id="bad-pin-length-test")


@pytest.mark.parametrize("env_name", ["NIXON_RELEASE_PIN",
                                      "NIXON_PROVENANCE_PUBKEY"])
def test_runtime_accepts_preferred_and_legacy_pin_names(tmp_path, env_name):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk, pin_commitment=_pin_commitment_for(_pin_secret()))
    proc = _run_artefact(artefact, {env_name: _pin_secret()})
    assert proc.returncode == 0, proc.stderr[-400:]
    assert "ran-ok" in proc.stdout


def test_runtime_preferred_release_pin_takes_precedence(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk, pin_commitment=_pin_commitment_for(_pin_secret()))
    good = _run_artefact(artefact, {
        "NIXON_RELEASE_PIN": _pin_secret(),
        "NIXON_PROVENANCE_PUBKEY": "cc" * 32,
    })
    assert good.returncode == 0, good.stderr[-400:]
    bad = _run_artefact(artefact, {
        "NIXON_RELEASE_PIN": "cc" * 32,
        "NIXON_PROVENANCE_PUBKEY": _pin_secret(),
    })
    assert bad.returncode != 0
    assert "ran-ok" not in bad.stdout


@pytest.mark.parametrize("bad_pin", ["ab", "ab" * 8, "ab" * 16,
                                     "ab" * 31, "ab" * 33, "zz" * 32])
def test_runtime_refuses_short_or_malformed_release_pin(tmp_path, bad_pin):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk, pin_commitment=_pin_commitment_for(_pin_secret()))
    proc = _run_artefact(artefact, {"NIXON_RELEASE_PIN": bad_pin})
    assert proc.returncode != 0
    assert "ran-ok" not in proc.stdout
    assert "malformed" in proc.stderr.lower(), proc.stderr[-400:]


def test_regression_f1_embedded_key_knowledge_does_not_satisfy_pin_gate(tmp_path):
    """F-1 final-form regression: the attacker extracts everything the
    artefact and token carry — embedded pubkey, token key material — and
    presents it as the pin. Under the decoupled-commitment design none of
    that material IS the pin: the pin is an independent secret whose sha256
    alone is embedded, so attacker knowledge cannot satisfy the gate."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk,
        pin_commitment=_pin_commitment_for(_pin_secret()))
    # attacker presents the publisher's own pubkey bytes as the pin —
    # exactly the extraction attack that defeated the equality-check design
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": _raw_pubkey_hex(sk)})
    assert proc.returncode != 0, (
        "extracted-key-as-pin must refuse under the decoupled commitment, "
        "got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout
def test_regression_f1_correct_pin_passes_and_wrong_refuses(tmp_path):
    """Discriminating power: same artefact, correct pin runs, wrong pin dies,
    missing pin dies (release policy), and the signature path is unaffected."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(
        tmp_path, sk,
        pin_commitment=_pin_commitment_for(_pin_secret()))
    proc_good = _run_artefact(artefact, {"NIXON_PROVENANCE_PUBKEY": _pin_secret()})
    assert proc_good.returncode == 0, (
        "correct pin must run, rc=%d stderr=%s"
        % (proc_good.returncode, proc_good.stderr[-300:]))
    assert "ran-ok" in proc_good.stdout
    proc_bad = _run_artefact(artefact, {"NIXON_PROVENANCE_PUBKEY": "cc" * 32})
    assert proc_bad.returncode != 0
    assert "ran-ok" not in proc_bad.stdout


def test_build_does_not_use_legacy_alias_as_pin_source(monkeypatch):
    """The legacy alias is runtime-only; builds require NIXON_RELEASE_PIN.

    NIXON_PROVENANCE_PUBKEY was also exported by the init wizard as the
    artifact signing public key, so accepting it at build time silently bound
    the release pin to public material. Build paths must ignore the alias;
    release-policy builds without NIXON_RELEASE_PIN are a build error.
    """
    import hashlib
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    from obfuscator.core.utils import fast_xor_bytes
    monkeypatch.delenv("NIXON_RELEASE_PIN", raising=False)
    monkeypatch.delenv("NIXON_PROVENANCE_PUBKEY", raising=False)
    monkeypatch.delenv("NIXON_REQUIRE_PROVENANCE", raising=False)
    pin = "12" * 32
    monkeypatch.setenv("NIXON_PROVENANCE_PUBKEY", pin)
    key = hashlib.sha256(b"k").hexdigest()
    blob = fast_xor_bytes(b"x = 1\n" * 4, bytes.fromhex(key))
    src = generate_hybrid_loader_script(
        native_blobs=None, bytecode_fallback=blob, key_hex=key,
        build_id="pin-alias-build")[0]
    assert '_NX_PIN_BOUND = "0" == "1"' in src
    assert hashlib.sha256(bytes.fromhex(pin)).hexdigest() not in src
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    try:
        generate_hybrid_loader_script(
            native_blobs=None, bytecode_fallback=blob, key_hex=key,
            build_id="pin-alias-build")
        raise AssertionError("release-policy build accepted legacy alias only")
    except RuntimeError as exc:
        assert "NIXON_RELEASE_PIN" in str(exc)


def test_build_apply_pin_key_mask_ignores_legacy_alias(monkeypatch):
    from obfuscator.key_emit import apply_pin_key_mask
    pin = "56" * 32
    monkeypatch.delenv("NIXON_RELEASE_PIN", raising=False)
    monkeypatch.setenv("NIXON_PROVENANCE_PUBKEY", pin)
    key = bytes(range(32))
    assert apply_pin_key_mask(key) == key
    monkeypatch.setenv("NIXON_RELEASE_PIN", "78" * 32)
    assert apply_pin_key_mask(key) == apply_pin_key_mask(key, "78" * 32)


def test_build_rejects_release_pin_equal_to_signing_public_key(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    from cryptography.hazmat.primitives import serialization
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    from obfuscator.core.utils import fast_xor_bytes
    from obfuscator.key_emit import apply_pin_key_mask
    sk = Ed25519PrivateKey.generate()
    seed = sk.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption()).hex()
    pub = sk.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    monkeypatch.setenv("NIXON_ARTEFACT_SIGN_KEY", seed)
    monkeypatch.delenv("NIXON_SIGN_KEY", raising=False)
    monkeypatch.setenv("NIXON_RELEASE_PIN", pub)
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    try:
        apply_pin_key_mask(bytes(range(32)))
        raise AssertionError("build accepted signing public key as pin")
    except ValueError as exc:
        assert "independent" in str(exc)
    key = "ab" * 32
    blob = fast_xor_bytes(b"x = 1\n" * 4, bytes.fromhex(key))
    try:
        generate_hybrid_loader_script(
            native_blobs=None, bytecode_fallback=blob, key_hex=key,
            build_id="pin-pubkey-build")
        raise AssertionError("build emitted signing public key as pin")
    except (RuntimeError, ValueError) as exc:
        assert "signing public key" in str(exc)


def test_nonhybrid_fallback_refuses_when_pin_or_operator_binding_configured():
    """The legacy non-hybrid path lacks pin/operator masks and must fail closed."""
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "obfuscator", "core", "pipeline.py"),
        encoding="utf-8").read()
    assert "_nonhybrid_binding_env" in src
    for name in ("NIXON_RELEASE_PIN", "NX_SEAL_SHARD", "NX_TABLE_SHARD"):
        assert name in src
    assert "NIXON_REQUIRE_HYBRID" in src
    assert "NIXON_REQUIRE_PROVENANCE" in src
    assert "refusing to ship the " in src
    assert "non-hybrid package" in src
