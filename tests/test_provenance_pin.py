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
    """A present pin is the VERIFICATION KEY ITSELF — remediation of the
    measured self-satisfiable anchor (benchmark campaign G2, finding F-1):
    the old check merely equality-compared the pin against the embedded key,
    so extracting the embedded key satisfied the gate and the "out-of-band"
    anchor travelled inside the artefact. Now the signature must verify
    under the pin-provided key bytes, which no artefact-resident value can
    satisfy."""
    snippet = emit_snippet(pin_required=True)
    compile(snippet, "<check>", "exec")
    assert "bytes.fromhex" in snippet, (
        "the pin arrives as raw hex and must be decoded before use")
    assert "_nx_prov_verify(" in snippet
    # the pin bytes feed the verifier directly
    assert "_nx_prov_pin_b, _nx_prov_sig_b, _nx_prov_msg()" in snippet
    # and the self-satisfiable equality comparison is GONE
    assert "_nx_prov_pin_b != _nx_prov_pk_b" not in snippet, (
        "the equality comparison against the embedded key is the measured "
        "F-1 weakness — it must not come back")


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


def _write_pin_artefact(tmp_path, private_key, pin_required=True):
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
        + emit_snippet(pin_required=pin_required)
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


def test_behavioral_wrong_pin_refuses(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(tmp_path, sk)
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": _raw_pubkey_hex(other)})
    assert proc.returncode != 0, (
        "wrong pin must refuse, got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout
    assert ("does not verify under the pinned publisher key" in proc.stderr
            or "does not match" in proc.stderr), proc.stderr[-400:]


def test_behavioral_correct_pin_runs(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    sk = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(tmp_path, sk)
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": _raw_pubkey_hex(sk)})
    assert proc.returncode == 0, (
        "correct pin must run, rc=%d stderr=%s"
        % (proc.returncode, proc.stderr[-400:]))
    assert "ran-ok" in proc.stdout


def test_behavioral_attacker_resign_refuses(tmp_path):
    """Re-signing with the attacker's own key must not self-consistently pass.

    The victim's pin stays in the environment (the out-of-band anchor); the
    artefact now carries the attacker's keypair, so the embedded signature
    verifies against the EMBEDDED key but the pin comparison must refuse it.
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    victim = Ed25519PrivateKey.generate()
    attacker = Ed25519PrivateKey.generate()
    artefact = _write_pin_artefact(tmp_path, attacker)
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": _raw_pubkey_hex(victim)})
    assert proc.returncode != 0, (
        "attacker re-sign must refuse, got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout


def test_regression_f1_embedded_key_knowledge_does_not_satisfy_pin_gate(tmp_path):
    """F-1 attack reproduction: the attacker extracts the embedded _NX_PROV_PK
    from the artefact and presents it AS the pin. Before the fix this satisfied
    the gate byte-for-byte. Now the embedded key IS the publisher key for a
    legitimately signed artefact — so this test must use a RE-SIGNED artefact:
    attacker signs with their own key, embeds their own pubkey, and sets the
    pin to that same pubkey. Under the victim's correct pin the artefact must
    die; the attacker's self-consistent pinning must not help them because the
    deployment pin is the publisher key, not theirs. What we assert here: with
    the TRUE publisher pin in the environment, the attacker-controlled
    re-signed artefact fails even though its embedded slot verifies against
    itself."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    publisher = Ed25519PrivateKey.generate()
    attacker = Ed25519PrivateKey.generate()
    # attacker re-signs a copy with their own key — slots self-consistent
    artefact = _write_pin_artefact(tmp_path, attacker)
    # victim environment carries the TRUE publisher pin (out of band)
    proc = _run_artefact(artefact,
                         {"NIXON_PROVENANCE_PUBKEY": _raw_pubkey_hex(publisher)})
    assert proc.returncode != 0, (
        "re-signed artefact must die under the true publisher pin even though "
        "its embedded slot is self-consistent, got rc 0: %s" % proc.stdout[-300:])
    assert "ran-ok" not in proc.stdout
def test_regression_f1_correct_pin_passes_only_publisher_signed(tmp_path):
    """The same correct pin must pass the publisher-signed artefact and refuse
    the attacker-signed one — the discriminating power the equality check never
    had."""
    import os as _os
    import shutil as _sh
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    publisher = Ed25519PrivateKey.generate()
    attacker = Ed25519PrivateKey.generate()
    good = _write_pin_artefact(tmp_path, publisher)
    sub = tmp_path / "attacker_build"
    sub.mkdir()
    bad = _write_pin_artefact(sub, attacker)
    pin = _raw_pubkey_hex(publisher)
    proc_good = _run_artefact(good, {"NIXON_PROVENANCE_PUBKEY": pin})
    assert proc_good.returncode == 0, (
        "publisher-signed artefact must run under the correct pin, rc=%d "
        "stderr=%s" % (proc_good.returncode, proc_good.stderr[-300:]))
    assert "ran-ok" in proc_good.stdout
    proc_bad = _run_artefact(bad, {"NIXON_PROVENANCE_PUBKEY": pin})
    assert proc_bad.returncode != 0
    assert "ran-ok" not in proc_bad.stdout
