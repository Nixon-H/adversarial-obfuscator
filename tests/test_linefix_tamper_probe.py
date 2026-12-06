"""LA-354 regression pins: tamper probes must pass ONLY on positive
evidence the integrity gate fired — never on mere syntax errors, crashes,
or timeouts caused by corrupted bytes."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "ci"))

from tamper_probe import (  # noqa: E402
    probe_tampered_copy, syntax_preserving_variants, KILL_CODE)


def _gated_artifact():
    """A minimal artifact with a genuine integrity gate over its blob."""
    blob = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo" * 12  # long base64-ish
    digest = hashlib.sha256(blob.encode()).hexdigest()
    src = (
        "import hashlib, os\n"
        "BLOB = \"%s\"\n"
        "EXPECTED = \"%s\"\n"
        "if hashlib.sha256(BLOB.encode()).hexdigest() != EXPECTED:\n"
        "    os._exit(137)\n"
        "print(\"payload-output\")\n"
    ) % (blob, digest)
    return src.encode()


def test_enforced_when_gate_fires(tmp_path):
    art = _gated_artifact()
    status, detail = probe_tampered_copy(
        art, "payload-output", dict(os.environ), str(tmp_path), timeout=30)
    assert status == "enforced", detail
    assert str(KILL_CODE) in detail


def test_ran_correct_is_detected_not_passed(tmp_path):
    """An artifact with NO integrity gate runs fine despite corruption —
    the probe must report ran_correct (integrity broken), never enforce."""
    blob = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo" * 12
    src = ("BLOB = \"%s\"\nprint(\"payload-output\")\n" % blob).encode()
    status, detail = probe_tampered_copy(
        src, "payload-output", dict(os.environ), str(tmp_path), timeout=30)
    assert status == "ran_correct", (status, detail)


def test_ungated_death_is_not_enforcement(tmp_path):
    """An artifact that dies for non-gate reasons must not count as
    enforcement evidence."""
    blob = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo" * 12
    # corrupting the blob makes len() small/zero -> division by zero crash
    src = (
        "BLOB = \"%s\"\n"
        "x = 1 // (len(BLOB) %% 3)\n"  # len is 324, 324%%3==0 -> always crashes
        "print(\"payload-output\")\n" % blob
    ).encode()
    # even the ORIGINAL crashes here; the probe will see non-zero/non-137 rc
    status, detail = probe_tampered_copy(
        src, "payload-output", dict(os.environ), str(tmp_path), timeout=30)
    assert status in ("ungated_failure", "no_probe"), (status, detail)
    assert status != "enforced"


def test_variants_are_syntax_preserving():
    art = _gated_artifact()
    variants = list(syntax_preserving_variants(art))
    assert variants, "expected at least one parseable variant"
    for v in variants:
        compile(v, "<v>", "exec")  # must not raise
        assert v != art  # and must differ


def test_probe_sites_require_gate_evidence():
    for rel in ("scripts/ci/runner_execution_test.py",
                "scripts/ci/e2e_protected_app.py",
                "scripts/ci/verify_artefact.py"):
        src = open(os.path.join(os.path.dirname(__file__), "..", rel)).read()
        # the old pass-on-any-failure shapes must be gone
        assert "correct_output = False" not in src or rel.endswith("verify_artefact.py")
        assert "enforced" in src or "_gate_evidence_run" in src
