"""§9 anti-rollback: refuse to run an older, weaker build.

The threat: once a protection flaw is fixed in build N+1, an attacker who can
substitute files re-installs build N, which still runs and still has the flaw.
A version number in a manifest does not stop that -- the attacker edits it too.

The protection is a monotonic integer level (not a marketing version, so
ordering cannot be gamed by "2.0.0-rc1" style strings) compared against a
high-water mark kept beside the artefact, MAC'd with the build key.

**Honest limit, asserted below so nobody forgets it:** the mark is client-side.
Deleting it, or running in a clean directory, lets the old build run again.
Real anti-rollback needs the issuer or a server to refuse old builds.
"""
import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator import rollback as rb  # noqa: E402

KEY = b"k" * 32


@pytest.fixture
def artefact(tmp_path):
    """A path in tmp_path; the module under test does all file I/O itself."""
    return str(tmp_path.joinpath("payload_protected.py"))


def test_first_install_records_the_level(artefact):
    result = rb.check_rollback(artefact, 5, KEY)
    assert result["level"] == 5
    assert result["previous"] == 0
    assert rb.read_mark(result["mark"]) == 5


def test_same_level_is_accepted(artefact):
    rb.check_rollback(artefact, 5, KEY)
    assert rb.check_rollback(artefact, 5, KEY)["previous"] == 5


def test_upgrade_raises_the_mark(artefact):
    rb.check_rollback(artefact, 5, KEY)
    assert rb.read_mark(rb.check_rollback(artefact, 7, KEY)["mark"]) == 7


def test_downgrade_is_refused(artefact):
    rb.check_rollback(artefact, 7, KEY)
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        rb.check_rollback(artefact, 6, KEY)


def test_downgrade_check_reads_the_mark_it_wrote(artefact):
    """The mark must survive a re-open: write then read it back."""
    mark = rb.check_rollback(artefact, 9, KEY)["mark"]
    assert rb.read_mark(mark) == 9
    with pytest.raises(RuntimeError):
        rb.check_rollback(artefact, 8, KEY)


def test_missing_mark_is_first_run_not_an_attack(artefact):
    """Absent mark must not brick a fresh install.

    A missing file means "first run here", not "attack": treating it as a
    failure would break every clean install. This is also the documented
    limit -- no mark, no memory.
    """
    assert rb.check_rollback(artefact, 1, KEY)["previous"] == 0


def test_level_must_be_a_non_negative_int(artefact):
    for bad in (-1, "5", 1.5, None):
        with pytest.raises(RuntimeError, match="non-negative int"):
            rb.check_rollback(artefact, bad, KEY)


def test_mac_is_bound_to_the_artefact_name():
    """A mark written for another product must not match this one."""
    assert rb._mac(KEY, 4, "other_product.py") != \
        rb._mac(KEY, 4, "payload_protected.py")


def test_mac_is_bound_to_the_level():
    assert rb._mac(KEY, 4, "p.py") != rb._mac(KEY, 5, "p.py")


def test_mac_is_bound_to_the_key():
    assert rb._mac(KEY, 4, "p.py") != rb._mac(b"other" * 8, 4, "p.py")


def test_corrupt_mark_degrades_to_zero(artefact):
    """A damaged mark reads as 0 rather than raising: it is a hint, not a key.

    LA-1436: the pre-fix test never corrupted anything -- it wrote a valid
    mark and read it back. Each corruption mode is now exercised against
    the measured honest contract."""
    import json as _json
    mark = rb.check_rollback(artefact, 3, KEY)["mark"]
    rb.write_mark(mark, KEY, 3, "payload_protected.py")
    assert rb.read_mark(mark) == 3  # precondition: valid mark reads back

    valid_bytes = open(mark, "rb").read()

    # corruption mode 1: not JSON at all
    open(mark, "wb").write(b"not json at all")
    assert rb.read_mark(mark) == 0, "non-JSON mark did not degrade to zero"

    # corruption mode 2: valid JSON, wrong schema
    open(mark, "w").write(_json.dumps({"level": 3, "mac": "x", "schema": "wrong"}))
    assert rb.read_mark(mark) == 0, "wrong-schema mark did not degrade to zero"

    # corruption mode 3: MAC tampering -- keyed reads must reject,
    # because a hand-edited lower level is the rollback-bypass primitive
    data = _json.loads(valid_bytes.decode())
    data["level"] = 1  # attacker lowers the high-water mark
    open(mark, "w").write(_json.dumps(data))
    keyed = rb.read_mark(mark, key=KEY, artefact_name="payload_protected.py")
    assert keyed == 0, (
        "MAC-tampered mark read as %r under the correct key -- "
        "hand-edited downgrade is obeyed" % (keyed,))

    # control: the untampered mark still verifies under the key
    open(mark, "wb").write(valid_bytes)
    assert rb.read_mark(mark, key=KEY,
                      artefact_name="payload_protected.py") == 3


def test_emitted_rollback_snippet_enforces_the_high_water_mark(tmp_path):
    artefact = tmp_path / "payload_protected.py"
    artefact.write_text("print('x')\n", encoding="utf-8")
    key_hex = (b"k" * 32).hex()
    root_key = bytes.fromhex(key_hex)

    def loaded(level):
        snippet = rb.emit_rollback_snippet(level)
        ns = {"__file__": str(artefact), "BLOB_KEY": root_key}
        exec(compile((snippet).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), str(artefact), "exec"), ns)
        return ns

    first = loaded(5)
    assert first["_nx_rollback_gate"]() == "ok"
    assert (tmp_path / rb.MARK_NAME).exists()

    downgrade = loaded(4)
    assert downgrade["_nx_rollback_gate"]() == "refused"

    upgrade = loaded(6)
    assert upgrade["_nx_rollback_gate"]() == "ok"
    assert rb.read_mark(str(tmp_path / rb.MARK_NAME),
                        key=rb.derive_mark_key(root_key),
                        artefact_name=artefact.name) == 6


def test_emitted_rollback_snippet_rejects_invalid_build_inputs(tmp_path):
    for level in (-1, "5"):
        with pytest.raises(ValueError):
            rb.emit_rollback_snippet(level)


def test_generated_loader_does_not_embed_the_payload_key_for_rollback(tmp_path):
    from obfuscator.core.pipeline import generate_hybrid_loader_script

    key_hex = "11" * 32
    src, _blobs, _fallback = generate_hybrid_loader_script(
        {}, b"print('RB_PAYLOAD_OK')", key_hex,
        build_id="rollback-test", protection_level=20,
        self_check=False)
    assert "_NX_ROLLBACK_KEY_HEX" not in src
    assert key_hex not in src
    assert "nx-rollback/v1/key:" in src



def test_emitted_rollback_lineage_root_survives_payload_key_rotation(tmp_path):
    artefact = tmp_path / "payload_protected.py"
    artefact.write_text("print('x')\n", encoding="utf-8")
    lineage_root = hashlib.sha256(b"nx-rollback-root:lineage-secret").digest()

    def loaded(level, payload_key):
        snippet = rb.emit_rollback_snippet(level)
        ns = {"__file__": str(artefact),
              "_NX_ROLLBACK_ROOT": lineage_root,
              "BLOB_KEY": payload_key}
        exec(compile((snippet).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), str(artefact), "exec"), ns)
        return ns

    assert loaded(5, b"a" * 32)["_nx_rollback_gate"]() == "ok"
    assert loaded(4, b"b" * 32)["_nx_rollback_gate"]() == "refused"
    assert loaded(6, b"c" * 32)["_nx_rollback_gate"]() == "ok"
    assert rb.read_mark(str(tmp_path / rb.MARK_NAME),
                        key=rb.derive_mark_key(lineage_root),
                        artefact_name=artefact.name) == 6


def test_generated_loader_lineage_survives_payload_key_rotation(tmp_path):
    import subprocess
    import sys
    from obfuscator.core.pipeline import generate_hybrid_loader_script

    artefact = tmp_path / "payload_protected.py"
    env = dict(os.environ, NIXON_LOG_REDIRECT="0", NIXON_LADDER_DEBUG="1")

    def write_and_run(level, key_hex):
        src, _blobs, _fallback = generate_hybrid_loader_script(
            {}, b"print('RB_PAYLOAD_OK')", key_hex,
            build_id="rollback-test", protection_level=level,
            customer_salt="lineage-secret", self_check=False)
        artefact.write_text(src, encoding="utf-8")
        return subprocess.run([sys.executable, str(artefact)],
                              capture_output=True, text=True, timeout=30,
                              env=env)

    first = write_and_run(20, "11" * 32)
    assert first.returncode == 0, first.stderr[-500:]
    downgrade = write_and_run(10, "22" * 32)
    assert downgrade.returncode == 137
    assert "rollback-refused" in downgrade.stderr
    assert "RB_PAYLOAD_OK" not in downgrade.stdout



def test_pipeline_wires_one_protection_level_into_loader_and_manifest():
    source = open("obfuscator/core/pipeline.py", encoding="utf-8").read()
    assert "args._protection_level = _rb_level" in source
    assert "protection_level=_rb_level" in source
    assert "protection_level=getattr(args, \"_protection_level\", None)" in source
    assert source.index("protection_level=_rb_level") < source.index(
        "protection_level=getattr(args, \"_protection_level\", None)")
    assert "int(time.time_ns())" in source


def test_generated_loader_enforces_rollback_before_payload(tmp_path):
    import subprocess
    import sys
    from obfuscator.core.pipeline import generate_hybrid_loader_script

    artefact = tmp_path / "payload_protected.py"
    env = dict(os.environ, NIXON_LOG_REDIRECT="0", NIXON_LADDER_DEBUG="1")

    def write_and_run(level):
        src, _blobs, _fallback = generate_hybrid_loader_script(
            {}, b"print('RB_PAYLOAD_OK')", "11" * 32,
            build_id="rollback-test", protection_level=level,
            self_check=False)
        artefact.write_text(src, encoding="utf-8")
        return subprocess.run([sys.executable, str(artefact)],
                              capture_output=True, text=True, timeout=30,
                              env=env)

    first = write_and_run(20)
    assert first.returncode == 0, first.stderr[-500:]
    assert (tmp_path / rb.MARK_NAME).exists()

    downgrade = write_and_run(10)
    assert downgrade.returncode == 137
    assert "rollback-refused" in downgrade.stderr
    assert "RB_PAYLOAD_OK" not in downgrade.stdout


def test_generated_loader_refuses_to_run_when_the_mark_is_unwritable(tmp_path):
    import subprocess
    import sys
    from obfuscator.core.pipeline import generate_hybrid_loader_script

    artefact = tmp_path / "payload_protected.py"
    src, _blobs, _fallback = generate_hybrid_loader_script(
        {}, b"print('RB_PAYLOAD_OK')", "11" * 32,
        build_id="rollback-test", protection_level=20,
        self_check=False)
    artefact.write_text(src, encoding="utf-8")
    tmp_path.chmod(0o500)
    try:
        result = subprocess.run(
            [sys.executable, str(artefact)], capture_output=True, text=True,
            timeout=30, env=dict(os.environ, NIXON_LOG_REDIRECT="0",
                                 NIXON_LADDER_DEBUG="1"))
    finally:
        tmp_path.chmod(0o700)
    assert result.returncode == 137
    assert "rollback-mark-unwritable" in result.stderr
    assert "RB_PAYLOAD_OK" not in result.stdout


def test_memfd_resident_artefact_uses_env_redirected_base():
    """2026-12-10 audit fix: inside the zip-packaging symlink farm the
    artefact's realpath resolves into memfd pseudo-space (/memfd:x
    (deleted)), where no writable directory exists -- the unconditional
    mark write died 'unwritable' and the fail-closed ladder killed every
    packed artefact.  The gate must honour NX_RB_BASE in exactly that
    residency class, and never for real-file artefacts."""
    from obfuscator.rollback import emit_rollback_snippet
    snippet = emit_rollback_snippet(3)
    assert "NX_RB_BASE" in snippet
    assert "memfd" in snippet or "/proc/self/fd" in snippet
    # ordering: the env redirect must be guarded by residency detection,
    # not unconditional -- an attacker-controlled env must not redirect
    # the marks of real-file artefacts.
    guard_pos = min(snippet.find("/proc/self/fd"), snippet.find("memfd"))
    env_pos = snippet.find("NX_RB_BASE")
    assert guard_pos < env_pos


def test_symlink_farm_template_present_in_zip_loader():
    """The zip loader must plant python members as memfd+symlink, never
    plaintext, where the platform supports it."""
    from obfuscator.core.sources import ZIP_LOADER_TEMPLATE
    assert "memfd_create" in ZIP_LOADER_TEMPLATE
    assert "/proc/self/fd/" in ZIP_LOADER_TEMPLATE
    assert "NX_RB_BASE" in ZIP_LOADER_TEMPLATE
    # The template ships as plaintext in every artefact: the native-core
    # string must not appear in it (build_on_platform grep trap).
    assert "nixon_core" not in ZIP_LOADER_TEMPLATE
