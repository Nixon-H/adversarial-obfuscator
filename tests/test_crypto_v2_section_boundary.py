"""Explicit negative tests for the section-layer security boundary.

The v2 native payload is protected by NXAE2, but sectioned packaging uses a
separate section layer (v3 packs). These tests pin the boundary analysis in
docs/CRYPTO_V2_SECTION_SECURITY.md: omission, duplication, reordering,
substitution and cross-build transplantation must fail closed.
"""
from __future__ import annotations

import base64
import copy
import json
import marshal
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.section_split import split_sealed, stream_join  # noqa: E402
from obfuscator.core.pipeline import (
    _stamp_hybrid_selfcheck,
    generate_hybrid_loader_script,
)  # noqa: E402
from obfuscator.core.utils import fast_xor_bytes  # noqa: E402

KEY_A = b"A" * 32
KEY_B = b"B" * 32
PAYLOAD = b"section-boundary-payload-" * 20


def _pack(key=KEY_A):
    return split_sealed(PAYLOAD, sections=4, key=key)


def test_section_omission_fails_closed():
    pack = _pack()
    pack["sections"].pop()
    with pytest.raises(ValueError):
        stream_join(pack, KEY_A)


def test_section_duplication_fails_closed():
    pack = _pack()
    pack["sections"].append(copy.deepcopy(pack["sections"][0]))
    with pytest.raises(ValueError):
        stream_join(pack, KEY_A)
    overwritten = _pack()
    overwritten["sections"][1] = copy.deepcopy(overwritten["sections"][0])
    with pytest.raises(ValueError):
        stream_join(overwritten, KEY_A)


def test_section_reordering_relabelling_fails_closed():
    pack = _pack()
    pack["sections"][0]["i"], pack["sections"][1]["i"] = (
        pack["sections"][1]["i"], pack["sections"][0]["i"])
    with pytest.raises(ValueError):
        stream_join(pack, KEY_A)


def test_section_substitution_fails_closed():
    host = _pack(KEY_A)
    donor = _pack(KEY_A)
    host["sections"][0] = copy.deepcopy(donor["sections"][0])
    with pytest.raises(ValueError):
        stream_join(host, KEY_A)


def test_cross_build_section_transplantation_fails_closed():
    host = _pack(KEY_A)
    other_build = _pack(KEY_B)
    host["sections"][0] = copy.deepcopy(other_build["sections"][0])
    with pytest.raises(ValueError):
        stream_join(host, KEY_A)


def test_v3_pack_binds_pack_identity_and_has_no_silent_v2_downgrade():
    pack = _pack()
    assert pack["v"] == 3
    assert "pack_nonce" in pack
    stripped = copy.deepcopy(pack)
    stripped.pop("pack_nonce")
    with pytest.raises(ValueError):
        stream_join(stripped, KEY_A)
    # Explicit legacy v2 compatibility remains opt-in only; default refuses.
    v2 = copy.deepcopy(pack)
    v2["v"] = 2
    v2.pop("pack_nonce")
    with pytest.raises(ValueError):
        stream_join(v2, KEY_A)


# ── Integration-level emitted-loader tests for the v2 sectioned path ──────
_BLANKS = {"windows": "", "linux": "", "darwin": ""}


def _emit_v2_sectioned(tmp_path, name="artifact.py", key=KEY_A,
                       marker="V2-SECTION-INTEGRATION-OK", self_check=False):
    payload = "print(%r)\n" % marker
    blob = zlib.compress(marshal.dumps(compile(payload, "<section>", "exec")))
    enc = fast_xor_bytes(blob, key)
    src, _, _ = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), key.hex(), self_check=self_check,
        section_split=True, section_count=4, crypto_profile="v2",
        build_id="v2-section-integration")
    if self_check:
        src = _stamp_hybrid_selfcheck(src, "11" * 32)
    path = tmp_path / name
    path.write_text(src, encoding="utf-8")
    return path, src


def _pack_from_src(src):
    m = re.search(r"_NX_SECTION_PACK = '([^']*)'", src) or \
        re.search(r'_NX_SECTION_PACK = "([^"]*)"', src)
    assert m, "no section pack in emitted v2 loader"
    return json.loads(base64.b85decode(m.group(1)).decode("utf-8")), m.group(1)


def _run_artifact(path, *, production_env=False, path_marker=None):
    if production_env:
        env = dict(os.environ, NIXON_LOG_REDIRECT="0")
    else:
        env = dict(os.environ, NIXON_LOG_REDIRECT="0",
                   NIXON_VERIFY_SKIP_VERSION_CHECK="1", NIXON_CI="1")
    if path_marker is not None:
        env["NIXON_PATH_MARKER"] = str(path_marker)
    return subprocess.run([sys.executable, str(path)], capture_output=True,
                          text=True, timeout=60, env=env)


def _rewrite_pack(src, old_b85, pack):
    new_b85 = base64.b85encode(
        json.dumps(pack, sort_keys=True).encode()).decode()
    return src.replace(old_b85, new_b85)


def test_v2_emitted_sectioned_artifact_executes(tmp_path):
    path, src = _emit_v2_sectioned(tmp_path)
    assert "_nx_section_join" in src
    assert 'FALLBACK_BLOB = "SECTIONED"' in src
    proc = _run_artifact(path)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.count("V2-SECTION-INTEGRATION-OK") == 1


@pytest.mark.parametrize("mutation", ["omit", "duplicate", "reorder", "strip_nonce", "v2_downgrade"])
def test_v2_emitted_loader_rejects_mutated_section_pack(tmp_path, mutation):
    path, src = _emit_v2_sectioned(tmp_path)
    pack, old = _pack_from_src(src)
    if mutation == "omit":
        pack["sections"].pop()
    elif mutation == "duplicate":
        pack["sections"].append(copy.deepcopy(pack["sections"][0]))
    elif mutation == "reorder":
        pack["sections"][0]["i"], pack["sections"][1]["i"] = (
            pack["sections"][1]["i"], pack["sections"][0]["i"])
    elif mutation == "strip_nonce":
        pack.pop("pack_nonce", None)
    elif mutation == "v2_downgrade":
        pack["v"] = 2
        pack.pop("pack_nonce", None)
    bad = tmp_path / ("bad-%s.py" % mutation)
    bad.write_text(_rewrite_pack(src, old, pack), encoding="utf-8")
    proc = _run_artifact(bad)
    assert "V2-SECTION-INTEGRATION-OK" not in proc.stdout
    if mutation == "v2_downgrade":
        # A v3 pack relabelled as v2 reaches section authentication and is
        # refused by the artifact-core authentication contract.
        assert proc.returncode == 6, (proc.returncode, proc.stdout, proc.stderr)
        assert proc.stderr == "artifact core authentication failed\n"
    else:
        # Structural pack corruption (missing/duplicate/reordered section or
        # missing v3 pack nonce) is rejected by the loader's documented
        # generic kill ladder: silent exit 137 with no payload output.
        assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
        assert proc.stdout == "" and proc.stderr == ""


def test_v2_emitted_loader_rejects_same_key_section_substitution(tmp_path):
    host_path, host_src = _emit_v2_sectioned(tmp_path, name="host.py", key=KEY_A)
    _, donor_src = _emit_v2_sectioned(
        tmp_path, name="donor.py", key=KEY_A, marker="DONOR-SAME-KEY-OK")
    host_pack, old = _pack_from_src(host_src)
    donor_pack, _ = _pack_from_src(donor_src)
    host_pack["sections"][0] = copy.deepcopy(donor_pack["sections"][0])
    bad = tmp_path / "same-key-substituted.py"
    bad.write_text(_rewrite_pack(host_src, old, host_pack), encoding="utf-8")
    proc = _run_artifact(bad)
    assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
    assert proc.stdout == "" and proc.stderr == ""
    assert "V2-SECTION-INTEGRATION-OK" not in proc.stdout
    assert "DONOR-SAME-KEY-OK" not in proc.stdout


def test_v2_emitted_loader_rejects_cross_build_section_splice(tmp_path):
    host_path, host_src = _emit_v2_sectioned(tmp_path, name="host.py", key=KEY_A)
    _, donor_src = _emit_v2_sectioned(
        tmp_path, name="donor.py", key=KEY_B, marker="DONOR-OK")
    host_pack, old = _pack_from_src(host_src)
    donor_pack, _ = _pack_from_src(donor_src)
    host_pack["sections"][0] = copy.deepcopy(donor_pack["sections"][0])
    bad = tmp_path / "spliced.py"
    bad.write_text(_rewrite_pack(host_src, old, host_pack), encoding="utf-8")
    proc = _run_artifact(bad)
    assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
    assert proc.stdout == "" and proc.stderr == ""
    assert "V2-SECTION-INTEGRATION-OK" not in proc.stdout
    assert "DONOR-OK" not in proc.stdout


def _restamp_after_mutation(src, secret="11" * 32):
    """Reset self-check slots and legitimately re-stamp mutated source.

    This lets a test pass the outer artifact-integrity gate and then exercise
    the section-authentication layer itself in the production-like loader.
    """
    src = re.sub(r'_NX_SELF_CK = "[0-9a-f]{64}"',
                 '_NX_SELF_CK = "' + "0" * 64 + '"', src)
    src = re.sub(r'_NX_SELF_HM = "[0-9a-f]{64}"',
                 '_NX_SELF_HM = "' + "0" * 64 + '"', src)
    return _stamp_hybrid_selfcheck(src, secret)


def test_v2_emitted_loader_production_integrity_control_and_mutation(tmp_path):
    """Production self-check path: valid artifact runs; mutation is caught."""
    path, src = _emit_v2_sectioned(
        tmp_path, name="production.py", self_check=True)
    assert "_NX_SELF_STAMPED = True" in src
    ok = _run_artifact(path, production_env=True)
    assert ok.returncode == 0, ok.stderr[-2000:]
    assert ok.stdout.count("V2-SECTION-INTEGRATION-OK") == 1

    pack, old = _pack_from_src(src)
    pack["sections"].pop()
    bad = tmp_path / "production-mutated.py"
    bad.write_text(_rewrite_pack(src, old, pack), encoding="utf-8")
    proc = _run_artifact(bad, production_env=True)
    assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
    assert "V2-SECTION-INTEGRATION-OK" not in proc.stdout
    assert "Self-check error:" in proc.stderr
    assert "merkle expected=" in proc.stderr or "hmac expected=" in proc.stderr


@pytest.mark.parametrize("mutation", [
    "omit", "duplicate", "reorder", "strip_nonce", "v2_downgrade",
    "same_key_substitution", "cross_build_splice",
])
def test_v2_production_outer_integrity_passes_then_section_auth_rejects(tmp_path, mutation):
    """Pass the outer self-check via legitimate re-stamp, then verify the
    section layer itself rejects the mutated pack and the join branch ran."""
    host_path, host_src = _emit_v2_sectioned(
        tmp_path, name="host.py", key=KEY_A, self_check=True)
    host_src = _restamp_after_mutation(host_src)
    host_path.write_text(host_src, encoding="utf-8")
    control_marker = tmp_path / "control-section-path.txt"
    control = _run_artifact(host_path, production_env=True,
                            path_marker=control_marker)
    assert control.returncode == 0, control.stderr[-2000:]
    assert control.stdout.count("V2-SECTION-INTEGRATION-OK") == 1
    assert "section-stream" in control_marker.read_text(encoding="utf-8")

    pack, old = _pack_from_src(host_src)
    if mutation == "omit":
        pack["sections"].pop()
    elif mutation == "duplicate":
        pack["sections"].append(copy.deepcopy(pack["sections"][0]))
    elif mutation == "reorder":
        pack["sections"][0]["i"], pack["sections"][1]["i"] = (
            pack["sections"][1]["i"], pack["sections"][0]["i"])
    elif mutation == "strip_nonce":
        pack.pop("pack_nonce", None)
    elif mutation == "v2_downgrade":
        pack["v"] = 2
        pack.pop("pack_nonce", None)
    elif mutation == "same_key_substitution":
        _, donor_src = _emit_v2_sectioned(
            tmp_path, name="donor-same.py", key=KEY_A,
            marker="DONOR-SAME-KEY-OK")
        donor_pack, _ = _pack_from_src(donor_src)
        pack["sections"][0] = copy.deepcopy(donor_pack["sections"][0])
    elif mutation == "cross_build_splice":
        _, donor_src = _emit_v2_sectioned(
            tmp_path, name="donor-cross.py", key=KEY_B, marker="DONOR-OK")
        donor_pack, _ = _pack_from_src(donor_src)
        pack["sections"][0] = copy.deepcopy(donor_pack["sections"][0])
    mutated = _rewrite_pack(host_src, old, pack)
    # Recompute the legitimate outer self-check stamp so the outer integrity
    # gate passes; the rejection must come from section validation.
    mutated = _restamp_after_mutation(mutated)
    bad = tmp_path / ("production-section-%s.py" % mutation)
    bad.write_text(mutated, encoding="utf-8")
    bad_marker = tmp_path / ("section-path-%s.txt" % mutation)
    proc = _run_artifact(bad, production_env=True, path_marker=bad_marker)
    assert "Self-check error:" not in proc.stderr
    assert bad_marker.exists()
    assert "section-stream" in bad_marker.read_text(encoding="utf-8")
    assert "V2-SECTION-INTEGRATION-OK" not in proc.stdout
    assert "DONOR-SAME-KEY-OK" not in proc.stdout
    assert "DONOR-OK" not in proc.stdout
    if mutation == "v2_downgrade":
        assert proc.returncode == 6, (proc.returncode, proc.stdout, proc.stderr)
        assert "artifact core authentication failed" in proc.stderr
    else:
        assert proc.returncode == 137, (proc.returncode, proc.stdout, proc.stderr)
