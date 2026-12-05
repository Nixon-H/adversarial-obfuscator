"""LA-143/144 regression pins: guard_build runs per-file RECORD integrity
verification on version-matched packages, and the documented escape hatch exists."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_record_wired_into_guard():
    import obfuscator.dep_guard as dg
    report = dg.guard_build(fail=False)
    assert "record" in report, "RECORD verification not wired into guard_build"
    assert "record_bad" in report


def test_record_covers_matched_only():
    import obfuscator.dep_guard as dg
    report = dg.guard_build(fail=False)
    for name in report["record"]:
        assert name in report["matched"], \
            "RECORD verification must target version-matched packages"


def test_escape_hatch_exists():
    import obfuscator.dep_guard as dg
    assert callable(getattr(dg, "_allow_drift", None))
    os.environ["NIXON_ALLOW_DEP_DRIFT"] = "1"
    try:
        report = dg.guard_build(fail=True)
        assert report.get("drift_allowed") or report["ok"]
    finally:
        del os.environ["NIXON_ALLOW_DEP_DRIFT"]


def test_tamper_detected_in_record(tmp_path):
    """Edited-in-place module must fail RECORD verification."""
    import obfuscator.dep_guard as dg
    # synthetic dist-info tree: write a module, record its hash, then edit it
    import base64, hashlib
    dist = tmp_path / "fake-1.0.dist-info"
    dist.mkdir()
    mod = tmp_path / "fake_mod.py"
    mod.write_bytes(b"x = 1\n")
    dig = base64.urlsafe_b64encode(hashlib.sha256(b"x = 1\n").digest()).rstrip(b"=").decode()
    (dist / "RECORD").write_text(f"fake_mod.py,sha256={dig},6\n")
    # now tamper the module — hash no longer matches
    mod.write_bytes(b"x = 2  # tampered\n")
    verdict = dg._record_digest(f"sha256={dig}", "6", str(mod))
    assert verdict is not True, "tampered file passed digest verification"
