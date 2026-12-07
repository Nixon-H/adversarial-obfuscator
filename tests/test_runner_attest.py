"""§7.9 farm-runner integrity: the runner attests, and control must check.

The review's argument: *"A compromised build runner can potentially bypass
every protection you carefully implemented in the compiler."* Nothing compared
what a runner said it built against what it was sent, so a runner that swapped
the payload or edited the transform layer produced a blob indistinguishable
from a genuine one.

Two halves are tested here, both LOCALLY (no farm, no credentials):

  * the DRIVER the workflow embeds must compile and emit the attestation
    fields -- read through ``render_farm_driver``, which returns the same text
    ``create_workflow`` assembles;
  * the CONTROLLER's ``verify`` must reject a different payload hash, a missing
    C hash, a missing Python version, an unattested blob, mismatched bytes, and
    an ABSENT attestation.

That last one is the design decision worth stating: a missing attestation is a
failure, not "no objection". A control that passes when the evidence is absent
is decoration.
"""
import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.runner_attest import (  # noqa: E402
    SCHEMA, payload_digest, summary, verify,
)

PAYLOAD = b"print('hello')\n"
DIGEST = payload_digest(PAYLOAD)


def _attestation(**overrides):
    base = {
        "schema": SCHEMA,
        "runner": {"os": "Linux", "machine": "x86_64", "python": "3.13.5",
                   "cython": "3.0.12", "gcc": "gcc (Debian 14.2.0)"},
        "payload_sha256": DIGEST,
        "c_sha256": "a" * 64,
        "seed": {"reproducible": "00", "diversified": "11"},
        "transforms": ["opaque-predicates"],
        "artifacts": {"payload.so": "b" * 64},
    }
    base.update(overrides)
    return base


# ── the controller must accept a genuine attestation ────────────────────

def test_genuine_attestation_passes():
    result = verify(_attestation(), DIGEST,
                    downloaded=[("payload.so", "b" * 64)])
    assert result["ok"] is True, result["problems"]


# ── and reject every way a runner can lie ───────────────────────────────

def test_a_different_payload_hash_is_rejected():
    """The runner must have built the bytes the controller sent."""
    result = verify(_attestation(payload_sha256="c" * 64), DIGEST,
                    downloaded=[("payload.so", "b" * 64)])
    assert result["ok"] is False
    assert any("payload hash mismatch" in p for p in result["problems"])


def test_a_missing_c_hash_is_rejected():
    result = verify(_attestation(c_sha256=""), DIGEST,
                    downloaded=[("payload.so", "b" * 64)])
    assert result["ok"] is False
    assert any("transformed C hash" in p for p in result["problems"])


def test_a_missing_python_version_is_rejected():
    """Without a toolchain record there is no provenance at all."""
    bad = _attestation()
    bad["runner"] = {"os": "Linux"}
    result = verify(bad, DIGEST, downloaded=[("payload.so", "b" * 64)])
    assert result["ok"] is False
    assert any("Python version" in p for p in result["problems"])


def test_a_required_toolchain_field_must_be_present():
    result = verify(_attestation(), DIGEST,
                    downloaded=[("payload.so", "b" * 64)],
                    require_toolchain=("cython", "msvc"))
    assert result["ok"] is False
    assert any("msvc" in p for p in result["problems"])


def test_an_unattested_download_is_rejected():
    """A blob the runner never mentioned could have come from anywhere."""
    result = verify(_attestation(), DIGEST,
                    downloaded=[("payload.pyd", "d" * 64)])
    assert result["ok"] is False
    assert any("never attested" in p for p in result["problems"])


def test_bytes_that_differ_from_the_attestation_are_rejected():
    """The runner attested one hash and handed back another."""
    result = verify(_attestation(), DIGEST,
                    downloaded=[("payload.so", "e" * 64)])
    assert result["ok"] is False
    assert any("does not match" in p for p in result["problems"])


@pytest.mark.parametrize("absent", [None, {}, "not a dict", 0])
def test_a_missing_attestation_is_a_failure_not_a_pass(absent):
    result = verify(absent, DIGEST)
    assert result["ok"] is False, (
        "an absent attestation was accepted: %r" % (absent,))


def test_a_wrong_schema_is_rejected():
    result = verify(_attestation(schema="something-else"), DIGEST,
                    downloaded=[("payload.so", "b" * 64)])
    assert result["ok"] is False


def test_no_artifacts_recorded_is_rejected_by_default():
    result = verify(_attestation(artifacts={}), DIGEST, downloaded=[])
    assert result["ok"] is False
    assert any("no artifact hashes" in p for p in result["problems"])


# ── the driver the workflow actually embeds ─────────────────────────────

def test_the_embedded_driver_compiles():
    """The runner text must be syntactically valid before a farm run.

    The f-string context has already produced two syntax bugs, where a literal
    braces dict was read as a format specifier, so compiling this text is the
    only cheap way to know the attestation code survives packaging.
    """
    from obfuscator.core.utils import render_farm_driver

    driver = render_farm_driver("payload.py")
    assert driver, "the driver rendered empty"
    compile(driver, "<farm-driver>", "exec")


def test_the_driver_and_yaml_carry_no_control_characters():
    """A backslash escape inside the f-string template becomes a control char.

    Measured run 44868914170: the template text 'Installer\\vswhere.exe' (a
    backslash-vee sequence) was consumed by the OUTER f-string as a vertical
    tab escape before the inner raw-string prefix applied. The rendered YAML
    carried a 0x0B, GitHub rejected the workflow, and the farm run died in
    zero seconds at parse time. This is the same trap as the braces dict
    (three strikes now), so the guard is mechanical: neither the driver nor
    the YAML may contain ANY C0 control character except tab and newline.
    """
    from obfuscator.core.utils import render_farm_driver, render_farm_yaml

    driver = render_farm_driver("payload.py")
    yaml_text = render_farm_yaml("payload.py")
    assert driver and yaml_text
    bad_driver = [pos for pos, ch in enumerate(driver)
                  if ord(ch) < 32 and ch not in "\t\n"]
    bad_yaml = [pos for pos, ch in enumerate(yaml_text)
                if ord(ch) < 32 and ch not in "\t\n"]
    assert not bad_driver, (
        "the rendered driver contains control char(s) at %r -- a backslash "
        "escape inside the f-string template was consumed at render time; "
        "context: %r" % (bad_driver[:3],
                         driver[bad_driver[0] - 60:bad_driver[0] + 60]
                         if bad_driver else ""))
    assert not bad_yaml, (
        "the rendered YAML contains control char(s) at %r -- GitHub will "
        "reject the workflow at parse time" % (bad_yaml[:3],))


def test_the_embedded_driver_emits_the_attestation_fields():
    from obfuscator.core.utils import render_farm_driver

    driver = render_farm_driver("payload.py")
    for field in ("nx-runner-attestation/v1", "payload_sha256", "c_sha256",
                  "artifacts", "runner-attestation.json", "cython", "gcc",
                  "clang"):
        assert field in driver, "driver does not record %r" % (field,)


def test_generated_farm_yaml_actions_are_sha_pinned():
    """The farm workflow is generated at runtime, so the static-workflow pin
    test cannot see it. A mutable action in this YAML would execute upstream
    code inside the exact runner that builds and attests native payloads."""
    import re

    from obfuscator.core.utils import render_farm_yaml

    yaml_text = render_farm_yaml("payload.py")
    refs = []
    for line in yaml_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or "uses:" not in line:
            continue
        ref = stripped.split("uses:", 1)[1].strip().split()[0]
        refs.append((ref, line))
    assert refs, "the generated farm workflow contains no action references"
    floating = [ref for ref, _line in refs
                if not re.search(r"@[0-9a-f]{40}$", ref)]
    assert not floating, "floating generated-farm action refs: %r" % floating
    uncommented = [ref for ref, line in refs if "pinned immutable;" not in line]
    assert not uncommented, (
        "generated-farm pins must carry the original action/version identity: "
        "%r" % uncommented)


def test_generated_farm_yaml_uploads_runner_attestation():
    """The controller fails closed on a missing attestation, so the workflow
    must return runner-attestation.json with every payload object."""
    from obfuscator.core.utils import render_farm_yaml

    yaml_text = render_farm_yaml("payload.py")
    marker = "- name: Upload Artifact"
    start = yaml_text.find(marker)
    assert start >= 0, "generated farm workflow has no Upload Artifact step"
    body = yaml_text[start:start + 1000]
    assert "path: |" in body
    assert "payload${{ matrix.suffix }}" in body
    assert "runner-attestation-payload${{ matrix.suffix }}.json" in body
    assert "Bind Attestation To Standard Artifact" in yaml_text
    assert "artifacts[std] = digest" in yaml_text


def test_the_embedded_driver_records_both_seeds():
    """Seed provenance travels with the attestation, per §5."""
    from obfuscator.core.utils import render_farm_driver

    driver = render_farm_driver("payload.py")
    assert "_repro_seed" in driver and "_divers_seed" in driver
    assert "reproducible" in driver and "diversified" in driver


def test_summary_is_human_readable():
    line = summary(_attestation())
    assert "Linux" in line and "3.13.5" in line and "payload=" in line
    assert summary(None) == "no attestation"


def test_payload_digest_matches_hashlib():
    assert payload_digest(PAYLOAD) == hashlib.sha256(PAYLOAD).hexdigest()


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── LA-1485: the controller executes against fixture attestations ───────
#
# The pre-fix controller tests searched pipeline.py for variable names,
# error strings and statement ordering; they never executed the controller
# against forged, missing or mismatched attestation files, so broken
# integration passed as long as the expected text survived.  The gate
# orchestration now lives in obfuscator/farm_attest_gate.py (extracted
# verbatim) and everything below EXECUTES it.

from obfuscator.farm_attest_gate import (  # noqa: E402
    collect_farm_attestation_problems, enforce_farm_attestation,
)


def _farm_fixture(tmp_path, blobs, docs):
    """Write native blobs and attestation docs into a download directory."""
    blob_dir = tmp_path / "blobs"
    blob_dir.mkdir(parents=True)
    for name, data in blobs.items():
        (blob_dir / name).write_bytes(data)
    import json as _json
    for name, doc in docs.items():
        if isinstance(doc, str):
            (blob_dir / name).write_text(doc, encoding="utf-8")
        else:
            (blob_dir / name).write_text(_json.dumps(doc), encoding="utf-8")
    return str(blob_dir)


def _gate_attestation(blob_name, blob_bytes, payload_sha, **overrides):
    base = {
        "schema": SCHEMA,
        "runner": {"os": "Linux", "machine": "x86_64", "python": "3.13.5",
                   "cython": "3.0.12", "gcc": "gcc (Debian 14.2.0)"},
        "payload_sha256": payload_sha,
        "c_sha256": "a" * 64,
        "seed": {"reproducible": "00", "diversified": "11"},
        "transforms": ["opaque-predicates"],
        "artifacts": {blob_name: hashlib.sha256(blob_bytes).hexdigest()},
        # ELF blobs carry no independent verdict ground truth, so the gate
        # consumes the runner-recorded verdict exactly as the inline
        # controller did; a genuine runner records a passing one.
        "hardening_verdict": {"ok": True, "missing": [], "wrong": []},
    }
    base.update(overrides)
    return base


def test_controller_accepts_a_genuine_download_directory(tmp_path):
    """Positive control: correct attestations verify clean through the gate.

    Without this passing, every refusal below could be vacuous -- a gate
    that rejects EVERYTHING rejects forgeries too, for the wrong reason.
    """
    blob = b"\x7fELF-genuine-object-bytes" * 8
    payload_sha = hashlib.sha256(b"uploaded-payload").hexdigest()
    doc = _gate_attestation("nx_linux.so", blob, payload_sha)
    blob_dir = _farm_fixture(
        tmp_path, {"nx_linux.so": blob},
        {"runner-attestation-nx_linux.so.json": doc})

    res = collect_farm_attestation_problems(blob_dir, payload_sha)
    assert res["ok"] is True, res["problems"]
    assert res["doc_count"] == 1
    assert enforce_farm_attestation(blob_dir, payload_sha)["ok"] is True


def test_controller_binds_attestation_to_the_exact_uploaded_source(tmp_path):
    """The pre-pass can upload .nx_farm_payload.py rather than `source`.

    Executed, not grepped: an attestation naming the digest of the exact
    uploaded bytes passes; the same attestation checked against the digest
    of any other bytes (e.g. the pre-transform source) is a refusal.
    """
    blob = b"\x7fELF-object" * 8
    uploaded = b"the exact bytes sent to the farm"
    upload_sha = hashlib.sha256(uploaded).hexdigest()
    other_sha = hashlib.sha256(b"the pre-transform source").hexdigest()
    doc = _gate_attestation("nx_linux.so", blob, upload_sha)
    blob_dir = _farm_fixture(
        tmp_path, {"nx_linux.so": blob},
        {"runner-attestation-nx_linux.so.json": doc})

    assert collect_farm_attestation_problems(
        blob_dir, upload_sha)["ok"] is True
    res = collect_farm_attestation_problems(blob_dir, other_sha)
    assert res["ok"] is False
    assert any("payload hash mismatch" in p for p in res["problems"]), res


def test_forged_payload_hash_is_refused_by_the_executed_gate(tmp_path):
    """A runner that built different bytes than it was sent is a refusal."""
    blob = b"\x7fELF-object" * 8
    honest_sha = hashlib.sha256(b"honest payload").hexdigest()
    forged_sha = hashlib.sha256(b"attacker payload").hexdigest()
    doc = _gate_attestation("nx_linux.so", blob, forged_sha)
    blob_dir = _farm_fixture(
        tmp_path, {"nx_linux.so": blob},
        {"runner-attestation-nx_linux.so.json": doc})

    res = collect_farm_attestation_problems(blob_dir, honest_sha)
    assert res["ok"] is False
    assert any("payload hash mismatch" in p for p in res["problems"])
    with pytest.raises(SystemExit):
        enforce_farm_attestation(blob_dir, honest_sha)


def test_failed_farm_attestation_is_fail_closed_by_default(tmp_path):
    """Attestation evidence is a gate, not a warning most builds may ignore.

    Executed: EVERY degraded shape -- missing record, forged bytes,
    mismatched payload -- ends in SystemExit, not in a warning the build
    may ignore.
    """
    blob = b"\x7fELF-object" * 8
    payload_sha = hashlib.sha256(b"uploaded").hexdigest()

    missing_dir = _farm_fixture(tmp_path / "a", {"nx_linux.so": blob}, {})
    with pytest.raises(SystemExit):
        enforce_farm_attestation(missing_dir, payload_sha)

    tampered_doc = _gate_attestation("nx_linux.so", b"different-bytes", payload_sha)
    tampered_dir = _farm_fixture(
        tmp_path / "b", {"nx_linux.so": blob},
        {"runner-attestation-nx_linux.so.json": tampered_doc})
    with pytest.raises(SystemExit):
        enforce_farm_attestation(tampered_dir, payload_sha)


def test_farm_attestation_verification_errors_are_fail_closed(tmp_path):
    """A verification error must not silently disarm the farm gate.

    Executed: pointing the gate at a directory that does not exist raises
    rather than returning a passing verdict -- an error is never a pass.
    """
    missing = str(tmp_path / "no-such-dir")
    try:
        collect_farm_attestation_problems(missing, "0" * 64)
    except Exception:
        pass
    else:
        raise AssertionError(
            "a verification error returned instead of raising -- the gate "
            "would pass when the evidence could not even be read")


def test_tampered_blob_bytes_are_refused(tmp_path):
    """Bytes that differ from what the runner attested are a refusal."""
    attested_blob = b"\x7fELF-original" * 8
    shipped_blob = b"\x7fELF-swapped!!" * 8
    payload_sha = hashlib.sha256(b"uploaded").hexdigest()
    doc = _gate_attestation("nx_linux.so", attested_blob, payload_sha)
    blob_dir = _farm_fixture(
        tmp_path, {"nx_linux.so": shipped_blob},
        {"runner-attestation-nx_linux.so.json": doc})

    res = collect_farm_attestation_problems(blob_dir, payload_sha)
    assert res["ok"] is False
    assert any("does not match the runner's attestation" in p
               for p in res["problems"]), res


def test_unparseable_attestation_is_no_attestation(tmp_path):
    """A record that does not parse has attested to nothing."""
    blob = b"\x7fELF-object" * 8
    payload_sha = hashlib.sha256(b"uploaded").hexdigest()
    blob_dir = _farm_fixture(
        tmp_path, {"nx_linux.so": blob},
        {"runner-attestation-nx_linux.so.json": "{not json"})
    res = collect_farm_attestation_problems(blob_dir, payload_sha)
    assert res["ok"] is False
    assert any("no attestation" in p for p in res["problems"]), res


def test_controller_requires_matching_per_artifact_attestation(tmp_path):
    """Each artifact must be bound to its OWN runner record.

    Two blobs download; only one carries a correct attestation.  The gate
    must name the unattested blob specifically -- renaming artifacts cannot
    launder one record into covering both.
    """
    blob_a = b"\x7fELF-object-a" * 8
    blob_b = b"\x7fELF-object-b" * 8
    payload_sha = hashlib.sha256(b"uploaded").hexdigest()
    doc_a = _gate_attestation("nx_linux.so", blob_a, payload_sha)
    blob_dir = _farm_fixture(
        tmp_path,
        {"nx_linux.so": blob_a, "nx_win.pyd": blob_b},
        {"runner-attestation-nx_linux.so.json": doc_a})

    res = collect_farm_attestation_problems(blob_dir, payload_sha)
    assert res["ok"] is False
    assert any(p.startswith("nx_win.pyd: ") for p in res["problems"]), res
    assert not any(p.startswith("nx_linux.so: ") for p in res["problems"]), res


def test_attested_hardening_failure_is_a_gate_failure(tmp_path):
    """§3: the hardening check must PASS, not merely be present."""
    blob = b"\x7fELF-object" * 8
    payload_sha = hashlib.sha256(b"uploaded").hexdigest()
    doc = _gate_attestation(
        "nx_linux.so", blob, payload_sha,
        hardening_verdict={"ok": False, "missing": ["nx"], "wrong": []})
    blob_dir = _farm_fixture(
        tmp_path, {"nx_linux.so": blob},
        {"runner-attestation-nx_linux.so.json": doc})
    res = collect_farm_attestation_problems(blob_dir, payload_sha)
    assert res["ok"] is False
    assert any("missing required nx" in p for p in res["problems"]), res


def test_uploaded_payload_digest_is_captured_before_temp_file_cleanup():
    """The cleanup finally-block must not make verification hash a deleted file."""
    pipe = open(os.path.join(ROOT, "obfuscator", "core", "pipeline.py"),
                encoding="utf-8").read()
    hash_pos = pipe.find('_farm_upload_sha = hashlib.sha256')
    upload_pos = pipe.find('_farm.upload_file(_farm_src, "payload.py")')
    # LA-240 reconciliation: the temp file is legitimately cleaned up in TWO
    # places -- the fail-closed exception path (before the SystemExit raise)
    # and the post-upload finally block.  The property this test pins is
    # about the finally-block cleanup, so anchor the search AFTER the upload
    # rather than matching the earlier exception-path cleanup and falsely
    # failing the ordering.
    cleanup_pos = pipe.find('if _farm_tmp and os.path.exists(_farm_tmp):',
                            upload_pos)
    assert 0 <= hash_pos < upload_pos < cleanup_pos
    # LA-1485: the comparison moved into farm_attest_gate.collect, which
    # the controller calls with the digest captured before cleanup.
    verify_pos = pipe.find('_ra_collect(_blob_dir, _farm_upload_sha)')
    assert verify_pos > cleanup_pos


def test_generated_driver_hardening_uses_imported_sys_module():
    """The farm driver imports sys, not _sys; a wrong reference made every
    hardening verdict an exception string rather than evidence."""
    from obfuscator.core.utils import render_farm_driver

    driver = render_farm_driver("payload.py")
    assert "_nh.check(_rep, sys.platform, _toolchain)" in driver
    assert "_nh.check(_rep, _sys.platform, _toolchain)" not in driver


# ── LA-1484: independent verification supersedes the runner's claim ─────

def test_independent_verdict_used_over_attestation():
    """LA-1484: when the controller recomputes the verdict from the
    downloaded bytes, the runner's claim is corroboration, not evidence."""
    from obfuscator.runner_attest import verify
    att = _attestation()
    att["hardening_verdict"] = {"ok": False, "missing": ["nx"]}
    # runner says FAILING but the object is actually fine -> disagreement
    # must surface, and the INDEPENDENT verdict governs the gate
    ind = {"ok": True, "missing": [], "wrong": []}
    res = verify(att, DIGEST, require_hardening=True,
                 independent_verdict=ind)
    assert any("misreported" in p for p in res["problems"]), \
        "runner/controller disagreement must be named"
    # a clean independent verdict must not fail on its own account
    assert not any("missing required" in p for p in res["problems"])


def test_independent_verdict_failure_fails_closed():
    from obfuscator.runner_attest import verify
    att = _attestation()
    att["hardening_verdict"] = {"ok": True, "missing": [], "wrong": []}
    # runner claims ok but independent recomputation finds nx missing
    ind = {"ok": False, "missing": ["nx"], "wrong": []}
    res = verify(att, DIGEST, require_hardening=True,
                 independent_verdict=ind)
    assert res["ok"] is False
    assert any("nx" in p for p in res["problems"]), \
        "the independent failure must govern, not the runner's claim"
    assert any("misreported" in p for p in res["problems"])


def test_attested_only_path_unchanged_without_independent():
    """positive control: without independent evidence the attested verdict
    is still consulted exactly as before (ELF gap honestly documented)."""
    from obfuscator.runner_attest import verify
    att = _attestation()
    att["hardening_verdict"] = {"ok": False, "missing": ["pie"]}
    res = verify(att, DIGEST, require_hardening=True)
    assert res["ok"] is False
    assert any("pie" in p for p in res["problems"])
