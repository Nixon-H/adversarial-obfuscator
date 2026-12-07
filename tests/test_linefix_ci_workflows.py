"""LA-1057/1058/1059/1060/1061/1062 regression pins: CI workflow honesty."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_la1057_acceptance_report_path():
    src = open(ROOT + "/.github/workflows/ci.yml", encoding="utf-8").read()
    assert 'replace("payload_probe_protected.py"' in src
    assert 'replace("payload_protected.py", "acceptance_report.json")' not in src.replace("payload_probe_protected.py", "X")


def test_la1058_build_linux_installs_deps():
    src = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    bl = src[src.index("  build-linux:"):]
    assert "pip install -r requirements.lock" in bl


def test_la1059_cross_artifact_gate():
    src = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    assert "Verify cross-compiled artifact exists" in src
    assert "failing honestly (LA-1059)" in src


def test_la1060_fuzz_crash_gate():
    src = open(ROOT + "/.github/workflows/build.yml", encoding="utf-8").read()
    assert "Fail on fuzz crash artifacts" in src
    assert "lane must be red (LA-1060)" in src


def test_la1061_key_sidecar_excluded():
    src = open(ROOT + "/.github/workflows/shadow-build.yml", encoding="utf-8").read()
    assert "!build/*.key" in src


def test_la1062_seed_consumed():
    src = open(ROOT + "/.github/workflows/shadow-build.yml", encoding="utf-8").read()
    assert "NX_BUILD_SEED" in src
    assert "no reproducibility control" in src
