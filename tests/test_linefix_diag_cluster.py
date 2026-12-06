"""LA-385/386/387 regression pins: diagnostic key freshness reads the real
blob key, per-stage timings cover the real stage landmarks, and the
not-for-release marker survives compilation."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.diagnostic import (  # noqa: E402
    DIAG_MARKER_ASSIGN, DiagClock, key_freshness, mark_diagnostic,
    resolve_blob_key)


# ---- LA-385 ----

def test_resolve_key_from_sidecar(tmp_path):
    enc = tmp_path / "encrypted.o"
    enc.write_bytes(b"x")
    key = os.urandom(32)
    (tmp_path / "encrypted.o.key").write_bytes(key)
    out = resolve_blob_key(str(enc), environ={})
    assert out["key_hex"] == key.hex()
    assert out["source"] == "sidecar"
    # and the freshness check now sees the REAL key
    assert key_freshness(out["key_hex"])["fresh"] is True


def test_resolve_key_env_override(tmp_path):
    enc = tmp_path / "encrypted.o"
    keyhex = os.urandom(32).hex()
    out = resolve_blob_key(str(enc), environ={"NIXON_ENC_RUNTIME_KEY": keyhex})
    assert out["key_hex"] == keyhex
    assert out["source"] == "env:NIXON_ENC_RUNTIME_KEY"


def test_resolve_key_skip_encrypt_honest(tmp_path):
    out = resolve_blob_key(str(tmp_path / "e.o"), environ={}, skip_encrypt=True)
    assert out["key_hex"] is None
    assert out["reason"] == "encryption-skipped-no-blob-key"


def test_resolve_key_missing_honest(tmp_path):
    out = resolve_blob_key(str(tmp_path / "e.o"), environ={})
    assert out["key_hex"] is None
    assert out["reason"] == "key-file-missing"


def test_build_never_references_diag_blob_key_attr():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "build.py")).read()
    assert "_diag_blob_key" not in src


# ---- LA-386 ----

def test_clock_full_stage_chain():
    clock = DiagClock()  # parse
    for stage in ("obfuscate", "irgen", "llvmgen", "encrypt", "relay",
                  "package", "done"):
        clock.mark(stage)
    report = clock.report()
    # every adjacent pair in the canonical chain is measured
    for stage in ("obfuscate", "irgen", "llvmgen", "encrypt", "relay",
                  "package", "done"):
        assert stage in report, f"{stage} missing from per-stage report"


def test_build_marks_all_stage_landmarks():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "build.py")).read()
    for stage in ("irgen", "llvmgen", "encrypt", "relay"):
        assert f'_diag_mark(opts, "{stage}")' in src


# ---- LA-387 ----

def test_marker_includes_executable_assignment(tmp_path):
    target = tmp_path / "out.py"
    target.write_text("x = 1\n")
    mark_diagnostic(str(target))
    text = target.read_text()
    assert "_NX_DIAGNOSTIC_BUILD" in text
    assert "NIXON-DIAGNOSTIC-BUILD" in text


def test_marker_assignment_compiles_and_survives(tmp_path):
    """The assignment form is real Python: it executes at import and the
    string is a module attribute — exactly what cython embeds in the .so."""
    target = tmp_path / "out.py"
    target.write_text("x = 1\n")
    mark_diagnostic(str(target))
    ns = {}
    exec(compile(target.read_text(), str(target), "exec"), ns)
    assert ns["_NX_DIAGNOSTIC_BUILD"] == \
        "NIXON-DIAGNOSTIC-BUILD: NOT FOR RELEASE"
    assert DIAG_MARKER_ASSIGN in target.read_text()
