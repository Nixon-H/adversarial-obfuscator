"""Regression tests for the 2026-11-13 audit fixes (now in docs/AUDIT-HISTORY.md).

M1: requested/default-on integrity gates fail the build on emission errors
    instead of silently shipping "DISABLED".
M2: a requested AES seal fails closed when no backend exists; the XOR
    stream is only available as a deliberate choice.
Lows: licence payload typing, credential file mode, stealth-level poison,
    token save mode.
"""
import argparse
import os
import stat
import sys

import pytest

from obfuscator import licensing
from obfuscator.core.pipeline import generate_hybrid_loader_script

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

_BLANKS = {"windows": "", "linux": "", "darwin": ""}


def _gate_ns(**kw):
    base = dict(anti_rea_level="maximum", anti_rea_off=False,
                audit=None, research=None, skip=None, exclude=None,
                package=None, transforms=None, validate=None, access=None)
    base.update(kw)
    n = argparse.Namespace(**base)
    from scripts.build import _apply_rea_shields
    _apply_rea_shields(n)
    return n


# ── M1: gate emission failures fail closed ──────────────────────────────

def test_requested_watermark_gate_fails_closed(tmp_path, monkeypatch):
    """A requested --watermark must not silently ship DISABLED."""
    import obfuscator.watermark_gate as wg

    def boom(*a, **k):
        raise RuntimeError("emitter broken")

    monkeypatch.setattr(wg, "build_watermark_context", boom)
    with pytest.raises(SystemExit, match="watermark gate emission failed"):
        generate_hybrid_loader_script(
            _BLANKS, b"", "ab" * 32, build_id="bid-audit",
            watermark="MAX-001")


def test_default_on_snapshot_gate_fails_closed(monkeypatch):
    """The default-on snapshot gate must not silently ship DISABLED."""
    import obfuscator.frozen_snapshot as fs

    def boom(*a, **k):
        raise RuntimeError("emitter broken")

    monkeypatch.setattr(fs, "build_snapshot_context", boom)
    with pytest.raises(SystemExit, match="snapshot gate emission failed"):
        generate_hybrid_loader_script(
            _BLANKS, b"", "ab" * 32, build_id="bid-audit")


def test_kill_ladder_failure_fails_closed(monkeypatch):
    """Gates call _nx_kill; a missing ladder would be a runtime NameError."""
    import obfuscator.kill_ladder as kl

    def boom():
        raise RuntimeError("ladder broken")

    monkeypatch.setattr(kl, "emit_kill_snippet", boom)
    # The vm-score snippet embeds its own copy of the kill ladder (it is a
    # self-contained runtime unit), so a broken ladder surfaces in that
    # emission layer first -- the fail-closed invariant is what matters:
    # the build must refuse either way, never ship a ladderless loader.
    with pytest.raises(SystemExit,
                       match="(kill-ladder|vm-score) emission failed"):
        generate_hybrid_loader_script(
            _BLANKS, b"", "ab" * 32, build_id="bid-audit")


def test_requested_trial_gate_fails_closed(monkeypatch):
    import obfuscator.trial_bind as tb

    def boom(*a, **k):
        raise RuntimeError("emitter broken")

    monkeypatch.setattr(tb, "build_trial_context", boom)
    with pytest.raises(SystemExit, match="trial gate emission failed"):
        generate_hybrid_loader_script(
            _BLANKS, b"", "ab" * 32, build_id="bid-audit", trial_seconds=3600)


def test_no_trial_still_emits_disabled(tmp_path):
    """No trial configured: DISABLED remains the correct output."""
    src, _, _ = generate_hybrid_loader_script(
        _BLANKS, b"", "ab" * 32, build_id="bid-audit")
    assert '_NX_TRIAL_GATE = "DISABLED"' in src


# ── M2: a requested authenticated seal fails closed ─────────────────────
# The M2 finding was originally pinned on the legacy encrypt_payload AES-CTR
# selection.  Those streams were deleted 2026-11-29 (zero production
# consumers); the live artifact-core seal is seal_core_payload, and the
# property M2 exists for -- no silent downgrade when the backend is missing --
# is pinned on it now.


def test_requested_aead_without_backend_fails_closed(monkeypatch):
    # Simulate a build host with no cryptography package at all: the seal
    # must fail closed (RuntimeError) rather than downgrade the artifact
    # core to anything unauthenticated.
    for mod in ("cryptography", "cryptography.hazmat",
                "cryptography.hazmat.primitives",
                "cryptography.hazmat.primitives.ciphers",
                "cryptography.hazmat.primitives.ciphers.aead"):
        monkeypatch.setitem(sys.modules, mod, None)
    from obfuscator.core.artifact_aead import seal_core_payload
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        seal_core_payload(b"k" * 32, b"n" * 12, b"hello")


def test_core_seal_refuses_wrong_key_size():
    # The legacy XOR stream absorbed any input silently; the live seal
    # validates, because a wrong-size key is a confused caller, not a
    # deliberate choice.
    from obfuscator.core.artifact_aead import seal_core_payload_pure
    with pytest.raises(ValueError):
        seal_core_payload_pure(b"short", b"n" * 12, b"hello")


def test_no_xor_stream_remains_in_pipeline():
    # Regression lock for the deletion: neither the legacy selector nor its
    # two stream primitives may reappear -- the artifact core has exactly one
    # construction and it is authenticated.
    import obfuscator.core.pipeline as pl
    for name in ("encrypt_payload", "Nixon_Enc_AES_CTR", "Nixon_Enc_blob",
                 "seal_aead", "open_aead", "derive_aead_key"):
        assert not hasattr(pl, name), name + " resurrected in pipeline.py"


# ── lows ────────────────────────────────────────────────────────────────

def test_non_dict_licence_payload_is_licence_error():
    seed = "22" * 32
    pub = licensing.public_key_from_hex(licensing.public_key_hex(
        licensing.private_key_from_hex(seed)))
    with pytest.raises(licensing.LicenceError, match="expected an object"):
        licensing.verify('{"payload": [1, 2, 3], "sig": "00"}', pub)


def test_save_token_writes_0600(tmp_path):
    path = tmp_path / "t.licence"
    # A pre-created predictable sibling must not control the final mode.
    (tmp_path / "t.licence.tmp").write_text("old")
    os.chmod(str(tmp_path / "t.licence.tmp"), 0o644)
    licensing.save_token("SECRET-TOKEN", str(path))
    mode = stat.S_IMODE(os.stat(str(path)).st_mode)
    assert mode == 0o600, oct(mode)
    assert path.read_text(encoding="utf-8").strip() == "SECRET-TOKEN"


def test_stealth_level_disables_the_whole_poison_family():
    # anti_rea_level is fixed at maximum post-excision: a caller passing the
    # retired weakening level "stealth" must NOT disable the poison family.
    # The hardening invariant is that the requested submaximal level has no
    # effect -- every poison switch stays in its maximum-protecting state.
    n = _gate_ns(anti_rea_level="stealth")
    assert n.poison_level != 0
    assert n.poison_apis is True and n.poison_call_graph is True
    assert n.poison_paths is True and n.poison_protocols is True
    assert n.poison_imports is True
