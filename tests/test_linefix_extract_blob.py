"""LA-1079: blob extraction refuses artifact-controlled path traversal.

Platform keys came from the artifact's NATIVE_BLOBS dict and were
concatenated into output paths unchecked -- ../ or absolute keys
escaped outdir into arbitrary file writes.
"""
import base64
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _artifact(plat, blob):
    s0 = base64.b64encode(b"\x01" * 32).decode()
    s1 = base64.b64encode(b"\x02" * 32).decode()
    return ("NATIVE_BLOBS = {%r: %r}\n_BLOB_S0 = %r\n_BLOB_S1 = %r\n"
            "_NX_BUILD_ID = 'x'\n_NX_CUSTOMER_SALT = ''\n_NX_LICENCE_BOUND = False\n"
            % (plat, blob, s0, s1))


def _extract(art_src, td):
    art = os.path.join(td, "art.py")
    with open(art, "w") as f:
        f.write(art_src)
    outdir = os.path.join(td, "out")
    os.makedirs(outdir, exist_ok=True)
    return subprocess.run(
        [sys.executable, "pydeobsbench/extract_blob.py", art, outdir, "k"],
        capture_output=True, timeout=30, cwd=ROOT), outdir


def test_traversal_key_refused():
    blob = base64.b64encode(b"\x00" * 30).decode()
    with tempfile.TemporaryDirectory() as td:
        r, _ = _extract(_artifact("../evil", blob), td)
        assert not os.path.exists(os.path.join(td, "evil.so")), \
            "traversal write escaped outdir (LA-1079)"
        assert r.returncode != 0 or b"refused" in r.stdout + r.stderr


def test_absolute_key_refused():
    blob = base64.b64encode(b"\x00" * 30).decode()
    with tempfile.TemporaryDirectory() as td:
        victim = os.path.join(td, "victim")
        os.makedirs(victim)
        r, _ = _extract(_artifact(victim + "/abs", blob), td)
        assert not os.path.exists(os.path.join(victim, "abs.so"))


def test_positive_control_legit_key_extracts():
    blob = base64.b64encode(b"A" * 30).decode()
    with tempfile.TemporaryDirectory() as td:
        r, outdir = _extract(_artifact("linux", blob), td)
        assert any(f.startswith("linux") for f in os.listdir(outdir)), \
            "legitimate extraction must keep working"
