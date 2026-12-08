"""Regression pins for the redaction-proxy audit findings (F1/F2, 2026-12-04).

F1: load_redactions must fail closed when a secret file is present but cannot
be loaded or parsed — silent partial coverage leaks secrets to the provider.
F2: streaming emission must never emit a partial secret split at the emit
boundary; spanning matches clamp emission until they can be redacted whole.
"""
import json
import sys
from pathlib import Path

import pytest

import os
import tempfile

os.environ['NX_PROXY_SECRETS_ROOT'] = tempfile.mkdtemp(prefix='nx-proxy-empty-')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 're-bench' / 'tools'))


def _write_variant(root, variant, licence=None, shard=None):
    sec = root / variant / 'cipher'
    sec.mkdir(parents=True)
    if licence is not None:
        (sec / 'runtime.licence').write_text(licence)
    if shard is not None:
        (sec / 'nx_seal_shard.hex').write_text(shard)
    return sec


def test_absent_secret_files_are_not_failures(tmp_path):
    """Nothing present means nothing to redact — initialisation must succeed."""
    import opencode_go_unix_proxy as proxy
    _write_variant(tmp_path, 'emptyvariant')  # directory exists, no secret files
    out = proxy.load_redactions(root=tmp_path)
    assert isinstance(out, list)


def test_present_but_corrupt_licence_is_fatal(tmp_path):
    """A licence that exists but cannot be parsed must abort initialisation."""
    import opencode_go_unix_proxy as proxy
    _write_variant(tmp_path, 'brokenvariant', licence='not-json{{{')
    with pytest.raises(SystemExit) as exc:
        proxy.load_redactions(root=tmp_path)
    assert 'refusing to serve traffic' in str(exc.value)


def test_present_valid_licence_loads_and_redacts(tmp_path):
    """Well-formed secrets load; absent optional inputs do not fatal."""
    import opencode_go_unix_proxy as proxy
    lic = json.dumps({'payload': {'key_material': 'km-test', 'nonce': 'nn', 'hwid': 'hh'}, 'sig': 's'})
    _write_variant(tmp_path, 'goodvariant', licence=lic, shard='ab12' * 16)
    out = proxy.load_redactions(root=tmp_path)
    blobs = [s for s, _ in out]
    assert lic.encode() in blobs
    assert b'km-test' in blobs


def test_unreadable_shard_is_fatal(tmp_path):
    """A shard file that exists but cannot be read must abort initialisation."""
    import opencode_go_unix_proxy as proxy
    sec = _write_variant(tmp_path, 'shardvariant', shard='ab12' * 16)
    shard_file = sec / 'nx_seal_shard.hex'
    shard_file.chmod(0o000)
    try:
        with pytest.raises(SystemExit):
            proxy.load_redactions(root=tmp_path)
    finally:
        shard_file.chmod(0o600)


# ---------- F2: spanning-safe emission window ----------

def _scan_clamp(pending, carry, redactions):
    """Reference implementation of the corrected emission window.

    Mirrors the emit() logic in the proxy handler: the cut point is
    len(pending)-carry, clamped back to the earliest match spanning the cut.
    Returns the number of bytes safe to emit.
    """
    cut = len(pending) - carry
    if cut <= 0:
        return 0
    earliest = cut
    for secret, _label in redactions:
        if not secret:
            continue
        pos = pending.find(secret)
        while pos != -1:
            end = pos + len(secret)
            if pos < cut < end:
                earliest = min(earliest, pos)
                break
            pos = pending.find(secret, pos + 1)
    return earliest


def test_spanning_complete_secret_is_clamped_not_leaked():
    """A complete secret straddling the cut clamps emission to its start.

    Blind cutting would emit the secret's prefix bytes raw and the retained
    tail could never reassemble it — the original F2 leak. The clamp must
    hold the entire match back so zero secret bytes are emitted.
    """
    secret = b'x' * 64
    redactions = [(secret, b'<redacted>')]
    carry = len(secret) - 1
    # pending = 150 filler + full 64-byte secret = 214 bytes.
    # cut = 214 - 63 = 151, inside the secret span (150..213): spanning case.
    pending = b'A' * 150 + secret
    cut = len(pending) - carry
    assert 150 < cut < 214
    n = _scan_clamp(pending, carry, redactions)
    assert n == 150  # clamped to the match start
    emitted = pending[:n]
    assert emitted == b'A' * 150  # pure filler — zero secret bytes emitted


def test_incomplete_secret_tail_stays_within_carry():
    """A partial secret at the buffer end is inside the carry region and the
    cut never reaches it — the carry mechanism itself protects partials."""
    secret = b'x' * 64
    redactions = [(secret, b'<redacted>')]
    carry = len(secret) - 1
    pending = b'A' * 100 + secret[:40]  # 140 bytes, secret incomplete
    cut = len(pending) - carry  # 77 — before the secret region entirely
    n = _scan_clamp(pending, carry, redactions)
    assert n <= cut  # the scan never emits into the carry-protected tail
    emitted = pending[:n]
    assert b'x' not in emitted  # no secret byte can be emitted


def test_non_spanning_content_emits_normally():
    """Content with no spanning match emits up to the carry boundary."""
    secret = b'S' * 32
    redactions = [(secret, b'<redacted>')]
    carry = len(secret) - 1
    pending = b'B' * 500  # no secret content at all
    n = _scan_clamp(pending, carry, redactions)
    assert n == 500 - carry


def test_complete_match_before_cut_still_redacted():
    """Matches entirely before the cut are emitted (redacted), not overheld."""
    secret = b'Z' * 32
    redactions = [(secret, b'<redacted>')]
    carry = len(secret) - 1
    pending = secret + b'C' * 500  # secret entirely in the early region
    n = _scan_clamp(pending, carry, redactions)
    assert n == len(pending) - carry  # full window emitted; redaction handles content


def test_proxy_emit_source_matches_reference_clamp():
    """Structural pin: the proxy emit() implements spanning-clamp, not blind cut."""
    src = Path(__file__).resolve().parent.parent.joinpath(
        're-bench/tools/opencode_go_unix_proxy.py').read_text()
    assert 'earliest=cut' in src
    assert 'pending.find(secret)' in src
    assert 'pos<cut<end' in src


# ---------- LA-1243: refresh must degrade, never kill worker threads ----------

def test_refresh_systemexit_keeps_inventory_and_does_not_raise(monkeypatch):
    """A broken-tree refresh raising SystemExit must be caught.

    Before LA-1243 the SystemExit escaped ``except Exception`` (it is a
    BaseException), killed the request thread silently, and -- because the
    refresh timestamp is only updated on the success path in the original
    cascade -- every later request died identically, surfacing client-side
    as immediate ECONNRESET on the first step of every lane.
    """
    import opencode_go_unix_proxy as proxy

    def boom():
        raise SystemExit('redaction initialisation incomplete; refusing to serve traffic: test')

    monkeypatch.setattr(proxy, 'load_redactions', boom)
    monkeypatch.setitem(proxy.__dict__, '_redactions_last_refresh', [0.0])
    before = list(proxy.REDACTIONS)
    # Must not raise despite the SystemExit inside the loader.
    proxy._maybe_refresh_redactions()
    assert list(proxy.REDACTIONS) == before


def test_refresh_success_union_merges(monkeypatch):
    """The union-merge contract survives the fix: new secrets enter coverage."""
    import opencode_go_unix_proxy as proxy
    sentinel = (b'la1243-sentinel-secret', b'<redacted-la1243>')
    monkeypatch.setattr(proxy, 'load_redactions', lambda: [sentinel])
    monkeypatch.setitem(proxy.__dict__, '_redactions_last_refresh', [0.0])
    try:
        proxy._maybe_refresh_redactions()
        assert sentinel in list(proxy.REDACTIONS)
    finally:
        if sentinel in proxy.REDACTIONS:
            proxy.REDACTIONS.remove(sentinel)


def test_all_three_proxies_catch_systemexit_in_refresh():
    """Structural pin across the benchmark proxy family."""
    tools = Path(__file__).resolve().parent.parent / 're-bench' / 'tools'
    for name in ('opencode_go_unix_proxy.py', 'kern_unix_proxy.py', 'tokenharbor_unix_proxy.py'):
        src = (tools / name).read_text()
        assert 'except SystemExit' in src, name + ': refresh must catch SystemExit (LA-1243)'
