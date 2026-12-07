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
