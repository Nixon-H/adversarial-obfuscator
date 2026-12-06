"""LA-1081: extraction failures are sticky in the exit status.

extract_blob.py reset ``rc = 0`` at the tail of every loop iteration, so
a later valid platform erased an earlier truncation/malformed/refusal
failure and automation treated malformed artifacts as fully analyzed.
Failures must now fail the run regardless of iteration order.
"""
import base64
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROBE = os.path.join(ROOT, "pydeobsbench", "extract_blob.py")


def _artifact(tmp_path, blobs):
    """Write a synthetic artifact carrying the given platform->bytes blobs."""
    s0 = bytes(range(32))
    s1 = bytes(32)  # key = s0 ^ s1 ^ mask(build-id), content irrelevant
    lines = ["NATIVE_BLOBS = {"]
    for plat, raw in blobs.items():
        lines.append("    %r: %r," % (plat, base64.b64encode(raw).decode()))
    lines.append("}")
    lines.append("_BLOB_S0 = %r" % base64.b64encode(s0).decode())
    lines.append("_BLOB_S1 = %r" % base64.b64encode(s1).decode())
    lines.append("_NX_BUILD_ID = 'test-build'")
    art = tmp_path / "artifact.py"
    art.write_text("\n".join(lines), encoding="utf-8")
    return str(art)


def _run(art, outdir):
    return subprocess.run([sys.executable, PROBE, art, str(outdir)],
                          capture_output=True, text=True)


def test_truncated_then_valid_fails_run(tmp_path):
    # platform sort order: 'aaa' truncated NXS1 first, 'zzz' valid last --
    # exactly the erase ordering the bug needed.
    art = _artifact(tmp_path, {
        "aaa": b"NXS1" + b"\x00" * 4,   # truncated envelope (< 20 bytes)
        "zzz": b"plain-not-nxs1-content",
    })
    proc = _run(art, tmp_path / "out")
    assert proc.returncode == 1, \
        "a truncated platform must fail the run even when a later one is valid"
    assert "truncated NXS1" in proc.stdout


def test_all_valid_succeeds(tmp_path):
    art = _artifact(tmp_path, {
        "linux": b"plain-not-nxs1-content",
        "win": b"more-content-here",
    })
    proc = _run(art, tmp_path / "out")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (tmp_path / "out").exists()


def test_unsafe_platform_key_fails_even_with_valid_later(tmp_path):
    art = _artifact(tmp_path, {
        "..": b"whatever-bytes-here",
        "zzz": b"valid-content",
    })
    proc = _run(art, tmp_path / "out")
    assert proc.returncode == 1
    assert "refused" in proc.stdout
