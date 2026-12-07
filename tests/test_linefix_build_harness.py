"""LA-1075/1076/1077/1078/1079/1080 regression pins: build-harness integrity."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_la1075_makefile_uses_hashed_lock():
    src = open(ROOT + "/Makefile", encoding="utf-8").read()
    install = src.split("install-deps:")[1].split("\n\n")[0]
    active = "\n".join(ln for ln in install.splitlines() if not ln.strip().startswith("#"))
    assert "--require-hashes -r requirements.lock" in active
    assert "pip3 install -r requirements.txt" not in active


def test_la1076_strip_not_suppressed():
    src = open(ROOT + "/Makefile", encoding="utf-8").read()
    for ln in src.splitlines():
        if ln.strip().startswith("-"):
            assert "strip" not in ln.lower(), ln


def test_la1077_fresh_venv():
    src = open(ROOT + "/Makefile", encoding="utf-8").read()
    verify = src.split("lock-verify:")[1].split("\n\n")[0]
    assert "mktemp -d" in verify
    assert "venv /tmp/nixon-lock-venv" not in verify.replace("nixon-lock-venv.XXXXXX", "")


def test_la1078_no_master_key_in_compose():
    src = open(ROOT + "/docker-compose.yml", encoding="utf-8").read()
    active = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "MASTER_KEY" not in active


def test_la1079_blob_path_containment():
    src = open(ROOT + "/pydeobsbench/extract_blob.py", encoding="utf-8").read()
    assert "os.path.basename(plat) != plat" in src
    assert "realpath(p).startswith(os.path.realpath(outdir)" in src


def test_la1080_blob_tempdir_cleanup():
    src = open(ROOT + "/pydeobsbench/extract_blob.py", encoding="utf-8").read()
    assert "auto_outdir" in src
    assert "shutil.rmtree(outdir" in src


def test_la1081_rc_sticky():
    src = open(ROOT + "/pydeobsbench/extract_blob.py", encoding="utf-8").read()
    assert "rc is sticky" in src
    assert "LA-1081" in src


def test_la1082_truncation_reported():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.safe_parse import extract_strings, LAST_SCAN
    big = b"A" * (70 << 20)  # 70 MiB -- beyond the 64 MiB cap
    extract_strings(big)
    assert LAST_SCAN["truncated"] is True
    assert LAST_SCAN["input_bytes"] == len(big)
    small = b"short-strings-here"
    extract_strings(small)
    assert LAST_SCAN["truncated"] is False


def test_la1083_utf8_not_corrupted():
    import sys
    sys.path.insert(0, ROOT)
    from pydeobsbench.safe_parse import extract_strings
    blob = "validutf8name".encode() + b"\xff" + "morevalid".encode() + b" padding!!"
    out = extract_strings(blob)
    joined = "\n".join(out)
    assert "validutf8name" in joined


def test_la1084_identity_variant_honestly_named():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass.py", encoding="utf-8").read()
    assert 'variants["fake_identity"] = base' not in src
    assert "identity_path_control_unmodified" in src
    assert "IDENTITY_FAKING_MEASURED = False" in src


def test_la1085_confidence_labeled_detection():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass.py", encoding="utf-8").read()
    assert "_payload_ran" in src
    assert "weak-heuristic" in src or "weak-marker" in src
    assert "strong" in src


def test_la1086_line_granular_replication():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass2.py", encoding="utf-8").read()
    assert "line-granular" in src or "lines = tampered.splitlines" in src
    assert "splitlines(keepends=True)" in src


def test_la1087_probe_cleanup_loud():
    src = open(ROOT + "/pydeobsbench/selfcheck_bypass2.py", encoding="utf-8").read()
    assert "_rmtree_or_complain" in src


def test_la1089_semantic_judge():
    src = open(ROOT + "/pydeobsbench/timing_probe.py", encoding="utf-8").read()
    assert "judge_algorithm" in src and "compose_verdict" in src


def test_la1090_budget_enforced():
    src = open(ROOT + "/pydeobsbench/timing_probe.py", encoding="utf-8").read()
    assert "over_budget" in src


def test_la1091_provider_redaction():
    src = open(ROOT + "/pydeobsbench/ai_probe.py", encoding="utf-8").read()
    assert "REDACTED-LIVE-CREDENTIAL" in src
    assert "live_credential_redactions" in src
    assert "AKIA" in src


def test_la1088_1092_truncation_disclosed():
    for f in ("timing_probe.py", "ai_probe.py"):
        src = open(ROOT + "/pydeobsbench/" + f, encoding="utf-8").read()
        assert '"truncated": truncated' in src, f
