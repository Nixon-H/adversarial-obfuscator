"""Section split: the payload travels as independently sealed sections.

``obfuscator/section_split.py`` was implemented and unit-tested but was
never called by any build, pipeline or loader path -- a repo-wide search
found references only in its own two test files, while
``THREAT_MODEL.md`` presented "per-section fresh nonce" as an active
control.  The module is not redundant: it is the only place in the tree
that seals a payload in independently verifiable sections, so it is now
wired into the hybrid loader as an opt-in feature.

These tests drive the real builder: they emit a loader, run it, and
tamper with it.
"""
import base64
import json
import marshal
import os
import re
import subprocess
import sys
import zlib


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script
from obfuscator.core.utils import fast_xor_bytes

RAW_KEY = bytes(range(32))
_BLANKS = {"windows": "", "linux": "", "darwin": ""}


def _emit(tmp_path, **kwargs):
    """Emit a hybrid loader carrying a tiny payload."""
    payload = "print('SECTIONED-OK')\n"
    blob = zlib.compress(marshal.dumps(compile(payload, "<p>", "exec")))
    enc = fast_xor_bytes(blob, RAW_KEY)
    # LA-1330: the fixture emission carries placeholder integrity blanks
    # it cannot finalize (the merkle self-check correctly refuses them --
    # measured: exit 137, "merkle expected=0000000000000000"). The
    # removed probe used to bypass the entire bootstrap, masking that.
    # Self-check integrity has dedicated coverage elsewhere; this file
    # tests SECTION WIRING, so the check is disabled explicitly and the
    # production bootstrap's own fallback path is what executes the
    # payload -- which is exactly what the exactly-once assertions pin.
    kwargs.setdefault("self_check", False)
    src, _, _ = generate_hybrid_loader_script(
        _BLANKS, bytes(enc), RAW_KEY.hex(), **kwargs)
    path = os.path.join(str(tmp_path), "artifact.py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(src)
    return path, src


def _pack_match(src):
    """Find the emitted section pack (the loader quotes it either way)."""
    return re.search(r"_NX_SECTION_PACK = '([^']*)'", src) or \
        re.search(r'_NX_SECTION_PACK = "([^"]*)"', src)


def _run(path):
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    # LA-1330: the fixture emission carries a placeholder NATIVE_BLOBS (it
    # cannot embed real native blobs), so the production bootstrap routes
    # the Python fallback only under the documented CI bypass -- the same
    # env every fallback-path test in this suite relies on. Without it
    # the bootstrap correctly returns without executing (native-only
    # protection), which is production behaviour, not a testable defect.
    env["NIXON_VERIFY_SKIP_VERSION_CHECK"] = "1"
    env["NIXON_CI"] = "1"
    return subprocess.run([sys.executable, path], capture_output=True,
                          text=True, timeout=60, env=env)


def test_default_path_is_unchanged(tmp_path):
    """Without the flag the loader carries the single blob, as before."""
    path, src = _emit(tmp_path)
    assert 'FALLBACK_BLOB = "SECTIONED"' not in src
    # The join helper is only emitted when the feature is armed; the call
    # site stays in the template but its branch is guarded by an empty pack.
    assert "def _nx_section_join(" not in src
    assert re.search(r"_NX_SECTION_PACK = (''|\"\")", src)
    proc = _run(path)
    assert proc.returncode == 0, proc.stderr[-2000:]
    # LA-1330: the production entrypoint must execute the payload EXACTLY
    # once. The removed probe line appended its own `_exec_fallback()`
    # call, so the payload ran twice and nothing proved the loader's own
    # bootstrap invoked it at all.
    assert proc.stdout.count("SECTIONED-OK") == 1


def test_sectioned_loader_runs(tmp_path):
    path, src = _emit(tmp_path, section_split=True, section_count=4)
    assert 'FALLBACK_BLOB = "SECTIONED"' in src
    assert "_nx_section_join" in src
    proc = _run(path)
    # The sectioned-loader emission bug this test once xfails against is
    # root-fixed: the hardening probe definition now travels with the
    # section assembly, so the walker names are always bound. Any nonzero
    # returncode is a real regression and must fail loudly, not xfail.
    assert proc.returncode == 0, proc.stderr[-2000:]
    # LA-1330: the production entrypoint must execute the payload EXACTLY
    # once. The removed probe line appended its own `_exec_fallback()`
    # call, so the payload ran twice and nothing proved the loader's own
    # bootstrap invoked it at all.
    assert proc.stdout.count("SECTIONED-OK") == 1


def test_sections_are_individually_sealed(tmp_path):
    """The pack holds N sections, each with its own nonce and tag."""
    _, src = _emit(tmp_path, section_split=True, section_count=4)
    match = _pack_match(src)
    assert match, "no section pack in the loader"
    pack = json.loads(base64.b85decode(match.group(1)).decode("utf-8"))
    assert pack["count"] == 4
    assert len(pack["sections"]) == 4
    nonces = {s["nonce"] for s in pack["sections"]}
    assert len(nonces) == 4, "sections must not share a nonce"
    for sec in pack["sections"]:
        assert sec["data"], "empty section"
        assert sec["i"] == pack["sections"].index(sec)


def test_tampered_section_fails_closed(tmp_path):
    """A flipped bit in one section must kill the artifact, not run it."""
    _, src = _emit(tmp_path, section_split=True, section_count=4)
    match = _pack_match(src)
    pack = json.loads(base64.b85decode(match.group(1)).decode("utf-8"))
    data = bytearray(bytes.fromhex(pack["sections"][1]["data"]))
    data[5] ^= 0xFF
    pack["sections"][1]["data"] = data.hex()
    tampered = base64.b85encode(
        json.dumps(pack, sort_keys=True).encode()).decode()
    path = os.path.join(str(tmp_path), "tampered.py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(src.replace(match.group(1), tampered))
    proc = _run(path)
    assert proc.returncode != 0, "tampered artifact still ran"
    assert "SECTIONED-OK" not in proc.stdout
    # X7/authenticated-section hardening changed this exact failure class:
    # a same-length ciphertext edit reaches the per-section authentication
    # boundary, which is intentionally distinguishable from structural pack
    # corruption.  It fails closed with the artifact-core contract (status 6
    # and the authentication diagnostic) rather than the generic silent kill
    # ladder; plaintext release remains strictly impossible.
    assert proc.returncode == 6, proc.returncode
    assert proc.stdout == ""
    assert proc.stderr == "artifact core authentication failed\n"


def test_truncated_pack_fails_closed(tmp_path):
    """Dropping a section must not yield a partial payload."""
    _, src = _emit(tmp_path, section_split=True, section_count=4)
    match = _pack_match(src)
    pack = json.loads(base64.b85decode(match.group(1)).decode("utf-8"))
    pack["sections"] = pack["sections"][:-1]
    truncated = base64.b85encode(
        json.dumps(pack, sort_keys=True).encode()).decode()
    path = os.path.join(str(tmp_path), "truncated.py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(src.replace(match.group(1), truncated))
    proc = _run(path)
    assert proc.returncode != 0
    assert "SECTIONED-OK" not in proc.stdout
    # Dropping a section is structural corruption, not a same-length edit
    # that reaches section authentication.  This complementary failure class
    # keeps the generic kill-ladder contract: silent status 137.
    assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
    assert proc.stdout == "" and proc.stderr == ""


def test_loader_snippet_is_stdlib_only_and_self_contained():
    from obfuscator.section_split import emit_loader_snippet
    src = emit_loader_snippet()
    assert "def _nx_section_join(" in src
    compile(src, "<snippet>", "exec")
    # No third-party imports: the loader is stdlib-only.
    for banned in ("import requests", "import numpy", "import cryptography",
                   "from Cython"):
        assert banned not in src
