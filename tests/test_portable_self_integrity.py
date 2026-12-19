"""Regression pins for the portable artefact self-integrity chain.

Before this mechanism the portable artefact carried no integrity chain
over its own bytes: the strict tamper probe (LA-354) died in the generic
``except: sys.exit(78)`` handler with no evidence the integrity layer
fired, and edits to the loader scaffolding -- the reverse-engineer patch
surface -- were undetectable by construction.  These tests pin the
post-fix contract: a stamped whole-file digest, correct execution of the
untampered artefact, and positive gate evidence (exit 137, nx-kill
marker) on every tamper class the CI probe exercises.
"""

import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.sources import (  # noqa: E402
    IDENTITY_GATE_STAGE,
    SELF_DIGEST_ZERO,
    inject_self_check_block,
    recursive_package,
    stamp_self_digest,
)


@pytest.fixture(scope="module")
def packed_artefact(tmp_path_factory):
    td = tmp_path_factory.mktemp("portable_selfck")
    src = td / "payload.py"
    src.write_text('print("SELFCHECK-PIN-OK")\n')
    out = td / "packed.py"
    recursive_package(str(src), str(out), layers=3, zip_count=1)
    return out


def _run(path, debug=True, timeout=60):
    env = dict(os.environ)
    if debug:
        env["NIXON_LADDER_DEBUG"] = "1"
    return subprocess.run([sys.executable, str(path)], capture_output=True,
                          timeout=timeout, env=env)


def test_artefact_digest_is_stamped_not_zero(packed_artefact):
    data = packed_artefact.read_bytes()
    zero_slot = ('_NX_SELF_DIGEST = "' + SELF_DIGEST_ZERO + '"').encode()
    assert zero_slot not in data, (
        "artefact shipped with an unstamped zero digest slot -- it would "
        "die on every host")


def test_untampered_artefact_runs_correctly(packed_artefact):
    proc = _run(packed_artefact)
    assert proc.returncode == 0, proc.stderr[-500:]
    assert b"SELFCHECK-PIN-OK" in proc.stdout


def test_single_byte_flip_dies_with_gate_evidence(packed_artefact, tmp_path):
    data = bytearray(packed_artefact.read_bytes())
    mid = len(data) // 2
    data[mid] = (data[mid] + 1) % 256
    variant = tmp_path / "flipped.py"
    variant.write_bytes(bytes(data))
    proc = _run(variant)
    assert proc.returncode == 137, (
        "tampered copy exited %d -- the integrity gate must kill it" % proc.returncode)
    assert b"nx-kill" in proc.stderr, (
        "kill ladder emitted no evidence marker under NIXON_LADDER_DEBUG")


def test_inert_trailing_comment_dies_with_gate_evidence(packed_artefact, tmp_path):
    data = packed_artefact.read_bytes()
    variant = tmp_path / "commented.py"
    variant.write_bytes(data.rstrip(b"\n") + b"# trailing comment, no newline")
    proc = _run(variant)
    assert proc.returncode == 137
    assert b"nx-kill" in proc.stderr


def test_syntax_preserving_probe_finds_enforcement(packed_artefact, tmp_path):
    """The CI strict probe itself must report enforcement, not an ungated death."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "ci"))
    from tamper_probe import probe_tampered_copy
    status, detail = probe_tampered_copy(
        packed_artefact.read_bytes(), "SELFCHECK-PIN-OK", dict(os.environ),
        str(tmp_path), timeout=60)
    assert status == "enforced", "%s: %s" % (status, detail)


def test_inject_refuses_non_artefact_shape():
    with pytest.raises(ValueError):
        inject_self_check_block("print('not an artefact')\n")


def test_stamp_requires_exactly_one_zero_slot():
    src = IDENTITY_GATE_STAGE + "print('x')\n"
    unstamped = inject_self_check_block(src)
    stamped = stamp_self_digest(unstamped)
    # Stamping twice must refuse: the zero slot is gone.
    with pytest.raises(ValueError):
        stamp_self_digest(stamped)
