"""§3 replay/rollback rows 4-7, measured (review register, seventh pass).

The first three rows of the register's attack table are measured against a
REAL signed artefact in the research log (§6f). These four are the rest:

  restore an older manifest           -> reject under the version policy
  restore an older signed artefact    -> reject when rollback is enabled
  replay after key rotation           -> follow the retirement policy, and
                                         assert the documented OFFLINE limit
  remove / corrupt persistent state   -> fail closed or documented recovery

Every case uses the real machinery (build_manifest / sign_manifest /
verify_manifest, rollback.check_rollback / read_mark) and pytest's tmp_path,
addressed through pathlib so no path is built by string concatenation.
"""
import json
import os
import sys

import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from obfuscator.build_manifest import (  # noqa: E402
    MANIFEST_PIN_ENV, verify_manifest, write_manifest,
)
from obfuscator.rollback import (  # noqa: E402
    MARK_NAME, check_rollback, read_mark, write_mark,
)

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
except ImportError:  # pragma: no cover
    Ed25519PrivateKey = None

pytestmark = pytest.mark.skipif(
    Ed25519PrivateKey is None, reason="cryptography absent")

BODY = "print('rb-row')\n"


def _new_artefact(tmp_path):
    handle = tmp_path / "payload_protected.py"
    handle.write_text(BODY, encoding="utf-8")
    return handle


def _read_json(path):
    return json.loads(open(path, "r", encoding="utf-8").read())


def _write_json(path, doc):
    from pathlib import Path
    Path(path).write_text(json.dumps(doc, indent=2, sort_keys=True),
                          encoding="utf-8")


# ── ROW 4: restore an older manifest ─────────────────────────────────────

def test_row4_a_lowered_protection_level_breaks_the_signature(tmp_path):
    """The level is inside the signed body, so lowering it is a forgery."""
    art = _new_artefact(tmp_path)
    publisher = Ed25519PrivateKey.generate()
    mpath = write_manifest(str(art), private_key=publisher,
                           transforms=["dead-blocks(3)", "junk-functions(3)"])
    current = _read_json(mpath)
    level_now = current.get("protection_level")
    assert isinstance(level_now, int) and level_now > 0, (
        "the manifest does not record a protection_level at all")
    assert verify_manifest(str(art), publisher.public_key())["ok"] is True

    current["protection_level"] = 1
    _write_json(mpath, current)
    res = verify_manifest(str(art), publisher.public_key())
    assert res["ok"] is False, (
        "a lowered protection_level still verified — the level is not "
        "covered by the signature")
    assert "signature invalid" in res["reason"], res["reason"]


def test_row4_an_older_manifest_is_refused_under_the_publisher_pin(
        tmp_path, monkeypatch):
    """A genuinely older manifest, re-signed by another key, is refused."""
    art = _new_artefact(tmp_path)
    publisher = Ed25519PrivateKey.generate()
    write_manifest(str(art), private_key=publisher, transforms=["t1"])
    attacker = Ed25519PrivateKey.generate()
    write_manifest(str(art), private_key=attacker, transforms=["t1"],
                   protection_level=1)
    monkeypatch.setenv(MANIFEST_PIN_ENV,
                       publisher.public_key().public_bytes_raw().hex())
    res = verify_manifest(str(art))
    assert res["ok"] is False, (
        "an older manifest re-signed by an untrusted key was accepted under "
        "the publisher pin")
    assert "signature invalid" in res["reason"], res["reason"]


# ── ROW 5: restore an older signed artefact ──────────────────────────────

def test_row5_a_downgrade_below_the_high_water_mark_is_refused(tmp_path):
    art = str(_new_artefact(tmp_path))
    mark = str(tmp_path / MARK_NAME)
    key = os.urandom(32)
    check_rollback(art, 5, key, override_path=mark)
    raised = None
    try:
        check_rollback(art, 3, key, override_path=mark)
    except RuntimeError as exc:
        raised = exc
    assert raised is not None, "an older artefact was ACCEPTED"
    assert "refusing to downgrade" in str(raised)
    assert check_rollback(art, 5, key,
                          override_path=mark)["previous"] == 5


def test_row5_the_level_comes_from_the_signed_manifest(tmp_path):
    """The level the rollback check consumes is the one the build signed."""
    art = str(_new_artefact(tmp_path))
    mpath = write_manifest(art, transforms=["a", "b", "c", "d"])
    level = _read_json(mpath).get("protection_level")
    assert level == 4, (
        "protection_level is not derived from the build's transforms: %r"
        % (level,))
    mark = str(tmp_path / MARK_NAME)
    key = os.urandom(32)
    check_rollback(art, level, key, override_path=mark)
    with pytest.raises(RuntimeError):
        check_rollback(art, level - 1, key, override_path=mark)


# ── ROW 6: replay after key rotation ─────────────────────────────────────

def test_row6_retired_key_refused_by_rotated_pin_but_old_pin_still_accepts(
        tmp_path, monkeypatch):
    """Rotation is pin replacement; the OFFLINE limit is asserted."""
    art = str(_new_artefact(tmp_path))
    retired = Ed25519PrivateKey.generate()
    write_manifest(art, private_key=retired)
    old_pin = retired.public_key().public_bytes_raw().hex()
    new_pin = Ed25519PrivateKey.generate().public_key() \
        .public_bytes_raw().hex()
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    monkeypatch.setenv(MANIFEST_PIN_ENV, new_pin)
    assert verify_manifest(art)["ok"] is False, (
        "a retired-key artefact was accepted under the rotated pin")
    monkeypatch.setenv(MANIFEST_PIN_ENV, old_pin)
    res = verify_manifest(art)
    assert res["ok"] is True, (
        "the documented old-pin limitation no longer holds — verification "
        "is offline, so an un-updated client keeps accepting")
    # LA-1409: the residual acceptance is now BOUNDED -- the artifact
    # carries a signed validity window, which is what the un-updated
    # client's wall clock enforces below.
    assert res.get("freshness", "").startswith("bounded"), res


def _resign_with_raw_key(manifest_path, private_key, **overrides):
    """Re-sign a manifest after editing it, as a retired-key attacker would.

    The production signing path caps the validity window; an attacker who
    holds the retired key does not use the production path -- they sign
    whatever body they want.  This helper reproduces exactly that: edit the
    signed body, recompute the canonical payload, sign with the raw key.
    """
    import base64
    doc = _read_json(manifest_path)
    for key, value in overrides.items():
        if value is None:
            doc.pop(key, None)
        else:
            doc[key] = value
    body = {k: v for k, v in doc.items() if k not in ("signature", "signed")}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    doc["signature"]["sig"] = base64.b64encode(
        private_key.sign(payload)).decode("ascii")
    _write_json(manifest_path, doc)
    return doc


def test_row6_expired_artifact_is_refused_even_under_the_old_pin(
        tmp_path, monkeypatch):
    """LA-1409: the freshness channel reaches clients pin replacement cannot.

    An artifact whose signed validity window has elapsed must be refused
    even by the un-updated offline client that still pins the retired key --
    bounded exposure replacing the unbounded pre-fix residual.
    """
    art = str(_new_artefact(tmp_path))
    retired = Ed25519PrivateKey.generate()
    # An artifact genuinely signed 200 days ago with the default 180-day
    # validity window carries exactly this signed shape: build timestamp
    # 200 days back, valid_until 20 days back, window inside the cap.
    # Re-signing the edited body with the original key is byte-for-byte
    # what time passing produces -- no verifier input is simulated.
    mpath = write_manifest(art, private_key=retired)
    doc = _read_json(mpath)
    now_ts = int(time.time())
    doc["build"]["timestamp"] = now_ts - 200 * 86400
    import base64
    doc["valid_until"] = now_ts - 20 * 86400
    body = {k: v for k, v in doc.items() if k not in ("signature", "signed")}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    doc["signature"]["sig"] = base64.b64encode(
        retired.sign(payload)).decode("ascii")
    _write_json(mpath, doc)
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    monkeypatch.setenv(MANIFEST_PIN_ENV,
                       retired.public_key().public_bytes_raw().hex())
    res = verify_manifest(art)
    assert res["ok"] is False, (
        "an expired artifact verified under the retired pin -- the "
        "freshness channel does not reach un-updated clients")
    assert "validity expired" in res["reason"], res["reason"]


def test_row6_attacker_cannot_stretch_validity_past_the_verifier_cap(
        tmp_path, monkeypatch):
    """The window ceiling is enforced verifier-side, not signer-side.

    A retired-key attacker re-signs the artifact with valid_until a decade
    past the build timestamp.  Production signing never emits that window,
    but verification is the trust boundary: the cap must refuse it.
    """
    art = str(_new_artefact(tmp_path))
    retired = Ed25519PrivateKey.generate()
    mpath = write_manifest(art, private_key=retired)
    doc = _read_json(mpath)
    build_ts = doc["build"]["timestamp"]
    _resign_with_raw_key(
        mpath, retired, valid_until=build_ts + 10 * 366 * 86400)
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    monkeypatch.setenv(MANIFEST_PIN_ENV,
                       retired.public_key().public_bytes_raw().hex())
    res = verify_manifest(art)
    assert res["ok"] is False, (
        "a decade-long attacker window verified -- the cap is signer-side "
        "politeness, not verifier-side enforcement")
    assert "exceeds the" in res["reason"], res["reason"]


def test_row6_future_dated_window_anchor_is_refused(tmp_path, monkeypatch):
    """Post-dating the build timestamp cannot launder a fresh window."""
    art = str(_new_artefact(tmp_path))
    retired = Ed25519PrivateKey.generate()
    mpath = write_manifest(art, private_key=retired)
    doc = _read_json(mpath)
    build_ts = doc["build"]["timestamp"]
    future = build_ts + 30 * 86400
    _resign_with_raw_key(
        mpath, retired,
        valid_until=future + 10 * 86400)
    doc = _read_json(mpath)
    doc["build"]["timestamp"] = future
    # re-sign once more so the post-dated timestamp itself is covered
    import base64
    body = {k: v for k, v in doc.items() if k not in ("signature", "signed")}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    doc["signature"]["sig"] = base64.b64encode(
        retired.sign(payload)).decode("ascii")
    _write_json(mpath, doc)
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    monkeypatch.setenv(MANIFEST_PIN_ENV,
                       retired.public_key().public_bytes_raw().hex())
    res = verify_manifest(art)
    assert res["ok"] is False, "a post-dated validity anchor verified"
    assert "in the future" in res["reason"], res["reason"]


def test_row6_stripping_the_validity_bound_breaks_trust(tmp_path, monkeypatch):
    """The bound cannot be removed: stripping breaks the signature, and a
    boundless signed manifest is a refusal under release policy."""
    art = str(_new_artefact(tmp_path))
    retired = Ed25519PrivateKey.generate()
    mpath = write_manifest(art, private_key=retired)
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    monkeypatch.setenv(MANIFEST_PIN_ENV,
                       retired.public_key().public_bytes_raw().hex())

    doc = _read_json(mpath)
    doc.pop("valid_until", None)
    _write_json(mpath, doc)  # stripped WITHOUT re-signing: forgery shape
    res = verify_manifest(art)
    assert res["ok"] is False
    assert "signature invalid" in res["reason"], res["reason"]

    # an attacker re-signing the stripped body restores signature validity
    # but the missing bound is itself a refusal under release policy
    _resign_with_raw_key(mpath, retired, valid_until=None,
                         validity_days=None)
    res2 = verify_manifest(art)
    assert res2["ok"] is False
    assert "no validity bound" in res2["reason"], res2["reason"]


# ── ROW 7: remove / corrupt persistent state ─────────────────────────────

def test_row7_removed_state_is_a_fresh_install(tmp_path):
    # genuine first run: no state anywhere reads as a fresh install.
    art = str(_new_artefact(tmp_path))
    mark = str(tmp_path / MARK_NAME)
    res = check_rollback(art, 4, os.urandom(32), override_path=mark)
    assert res["previous"] == 0, "a removed mark was not a fresh install"
    assert os.path.exists(mark), "the mark was not re-created"


def test_row7_deleting_one_anchor_no_longer_erases_the_mark(tmp_path):
    """LA-1408: the single-file bypass is closed by redundant anchors.

    Install level 50, delete the primary mark file -- the surviving anchors
    still enforce, the downgrade is refused, and the partial loss surfaces
    as compromise evidence instead of passing silently as a fresh install.
    """
    art = str(_new_artefact(tmp_path))
    mark = str(tmp_path / MARK_NAME)
    key = os.urandom(32)
    check_rollback(art, 50, key, override_path=mark)
    os.unlink(mark)
    import pytest
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        check_rollback(art, 2, key, override_path=mark)
    res = check_rollback(art, 50, key, override_path=mark)
    assert res["previous"] == 50
    assert "compromise_evidence" in res, "partial anchor loss must surface"


def test_row7_corrupt_state_falls_back_to_fresh_install_semantics(tmp_path):
    art = str(_new_artefact(tmp_path))
    handle = tmp_path / MARK_NAME
    handle.write_text("{not json", encoding="utf-8")
    res = check_rollback(art, 4, os.urandom(32), override_path=str(handle))
    assert res["previous"] == 0, "corrupt state produced a trusted level"
    # LA-1408: corruption is never a natural state -- it surfaces as
    # compromise evidence rather than passing silently.
    assert "compromise_evidence" in res, "corruption must surface as evidence"


def test_row7_a_forged_mac_cannot_lower_the_mark(tmp_path):
    """THE DEFECT THIS ROW FOUND (2026-11-22).

    read_mark returned the stored level WITHOUT verifying the MAC, so an
    attacker who edited the level downward was obeyed — write_mark MAC'd the
    value but nothing ever checked it. The MAC is now verified on read: a
    forged mark reads as 0 (fresh-install), never as a trusted lower level.
    """
    art = str(_new_artefact(tmp_path))
    mark = str(tmp_path / MARK_NAME)
    key = os.urandom(32)
    check_rollback(art, 50, key, override_path=mark)
    data = _read_json(mark)
    data["level"] = 1
    _write_json(mark, data)
    assert read_mark(mark, key=key,
                     artefact_name=os.path.basename(art)) == 0, (
        "a forged MAC was trusted as a real level")
    # LA-1408: forging ONE anchor no longer lowers the high-water mark --
    # the surviving redundant anchors still enforce level 50, so the
    # downgrade is refused and the forgery surfaces as compromise evidence.
    import pytest
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        check_rollback(art, 2, key, override_path=mark)
    res = check_rollback(art, 50, key, override_path=mark)
    assert res["previous"] == 50, res
    assert "compromise_evidence" in res, "the forged anchor must surface"


def test_row7_a_valid_mac_is_still_honoured(tmp_path):
    """The MAC check must not break the legitimate path."""
    art = str(_new_artefact(tmp_path))
    mark = str(tmp_path / MARK_NAME)
    key = os.urandom(32)
    write_mark(mark, key, 9, os.path.basename(art))
    assert read_mark(mark, key=key,
                     artefact_name=os.path.basename(art)) == 9
    with pytest.raises(RuntimeError):
        check_rollback(art, 8, key, override_path=mark)
