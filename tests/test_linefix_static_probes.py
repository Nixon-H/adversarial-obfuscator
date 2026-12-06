"""LA-1125/LA-1128: platform selection honesty and pack integrity.

LA-1125: native-blob analysis fell back to the first truthy dict value --
an arbitrary platform's object silently substituted into host hardening
claims.  Selection is now host-keyed (same key the runtime uses), and a
missing host blob is reported with the embedded platform list.

LA-1128: payload-section decoding never verified the pack section count
nor rejected missing/duplicate indices, so a truncated or inconsistent
pack produced a partial payload still reported as derived.  Pack integrity
is now validated before any section is trusted.
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench import static_probes  # noqa: E402


def _artifact(tmp_path, extra_lines):
    s0 = bytes(range(32))
    s1 = bytes(32)
    lines = [
        '_BLOB_S0 = "%s"' % base64.b64encode(s0).decode(),
        '_BLOB_S1 = "%s"' % base64.b64encode(s1).decode(),
        '_NX_BUILD_ID = "test-build"',
    ] + extra_lines
    art = tmp_path / "art.py"
    art.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # the probe's key derivation, mirrored so fixtures are genuinely valid
    raw = bytearray(a ^ b for a, b in zip(s0, s1))
    mask = hashlib.sha256(b"test-build").digest()
    key = bytes(b ^ mask[i % 32] for i, b in enumerate(raw))
    return str(art), key


def _section(key, index, payload):
    nonce = hashlib.sha256(b"nonce-%d" % index).digest()[:16]
    sk = hashlib.sha256(b"nx-section-key:" + key
                        + index.to_bytes(4, "big") + nonce).digest()
    part = payload
    tag = hmac.new(sk + nonce, part, hashlib.sha256).digest()
    tagged = tag + part
    stream = bytearray()
    c = 0
    while len(stream) < len(tagged):
        stream.extend(hashlib.sha256(sk + nonce + c.to_bytes(8, "big")).digest())
        c += 1
    enc = bytes(a ^ b for a, b in zip(tagged, stream[:len(tagged)]))
    return {"i": index, "nonce": nonce.hex(), "data": enc.hex()}


def _pack_line(key, count, indices, payload=b"\x00" + zlib.compress(b"secret-bits")):
    sections = [_section(key, i, payload) for i in indices]
    pack = {"count": count, "sections": sections}
    return "_NX_SECTION_PACK = '%s'" % base64.b85encode(
        json.dumps(pack).encode()).decode()


# ---------- LA-1128 ----------


def test_valid_pack_still_derives(tmp_path):
    # count/indices consistent: single section covering the whole payload
    payload = b"\x00" + zlib.compress(b"x")
    art, key = _artifact(tmp_path, [])
    line = _pack_line(key, 1, [0], payload=payload)
    art, key = _artifact(tmp_path, [line])
    row = static_probes.probe_payload_strings(art)
    assert row.get("derived") is True, row


def test_duplicate_indices_refused(tmp_path):
    art, key = _artifact(tmp_path, [])
    line = _pack_line(key, 2, [0, 0])
    art, key = _artifact(tmp_path, [line])
    row = static_probes.probe_payload_strings(art)
    assert row.get("derived") is False
    assert "inconsistent section pack" in row.get("reason", "")


def test_missing_index_is_not_a_derivation(tmp_path):
    art, key = _artifact(tmp_path, [])
    # declares 3 sections, carries only index 0 -- the classic partial pack
    line = _pack_line(key, 3, [0])
    art, key = _artifact(tmp_path, [line])
    row = static_probes.probe_payload_strings(art)
    assert row.get("derived") is False, \
        "a truncated pack must never report a derived payload"
    assert "inconsistent" in row.get("reason", "")


def test_count_mismatch_refused(tmp_path):
    art, key = _artifact(tmp_path, [])
    line = _pack_line(key, 1, [0, 1])  # count 1 but two sections
    art, key = _artifact(tmp_path, [line])
    row = static_probes.probe_payload_strings(art)
    assert row.get("derived") is False


# ---------- LA-1125 ----------


def _host_key():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform.startswith("darwin"):
        return "darwin"
    if os.environ.get("ANDROID_ROOT"):
        return "android"
    return "linux"


def test_missing_host_blob_is_reported_not_substituted(tmp_path):
    other = "windows" if _host_key() != "windows" else "linux"
    blobs_line = "NATIVE_BLOBS = {%r: 'AAAABBBB'}" % other
    art, _key = _artifact(tmp_path, [blobs_line])
    row = static_probes.probe_native_blob(art, {"names": []})
    assert row.get("derived") is False
    assert row.get("embedded_platforms") == [other]
    assert "host platform" in row.get("reason", ""), row


def test_no_arbitrary_fallback_when_several_blobs(tmp_path):
    others = {"linux", "windows", "darwin"} - {_host_key()}
    blobs_line = "NATIVE_BLOBS = {%s}" % ", ".join(
        "%r: 'AAAABBBB'" % o for o in sorted(others))
    art, _key = _artifact(tmp_path, [blobs_line])
    row = static_probes.probe_native_blob(art, {"names": []})
    assert row.get("derived") is False, \
        "an arbitrary platform's object must never stand in for the host's"
    assert len(row.get("embedded_platforms", [])) == len(others)
