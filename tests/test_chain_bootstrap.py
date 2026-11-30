"""Regression pins for the chained-decryption runtime consumer.

Crypto-binding previously generated a random chain secret per build and
discarded it -- nothing could ever decrypt the fragments.  These tests pin
the repaired contract: execution-state-derived secrets, honest roundtrip,
and fail-closed rejection of every tamper mode.
"""
import base64
import re
import subprocess
import sys

import pytest

from scripts.binding.chain_bootstrap import (
    build_chained_artifact,
    compute_self_digest,
    derive_chain_secret,
)

PAYLOAD = b"import sys; sys.stdout.write('CHAINED-EXEC-OK\\n'); sys.stdout.flush()\n"


@pytest.fixture
def artifact(tmp_path):
    out = str(tmp_path / "chained.py")
    meta = build_chained_artifact(PAYLOAD, out)
    return out, meta


def test_roundtrip_executes_payload(artifact):
    out, meta = artifact
    assert meta["fragments"] >= 2
    r = subprocess.run([sys.executable, out], capture_output=True, text=True, timeout=30)
    assert "CHAINED-EXEC-OK" in r.stdout, f"payload did not execute: {r.stderr}"


def test_self_digest_stable_after_embedding(artifact):
    out, meta = artifact
    with open(out, "rb") as f:
        assert compute_self_digest(f.read()).hex() == meta["digest_hex"]


def test_digest_is_not_static_constant(artifact):
    # the derivation input must be the artifact's own bytes, not a constant
    out, _ = artifact
    with open(out, "rb") as f:
        digest = compute_self_digest(f.read())
    assert derive_chain_secret(digest) != derive_chain_secret(b"\x00" * 32)


def test_bootstrap_tamper_rejected(artifact, tmp_path):
    out, _ = artifact
    src = open(out).read()
    tampered = src.replace("_skip = True", "_skip = False  # t", 1)
    assert tampered != src
    t = str(tmp_path / "t1.py")
    open(t, "w").write(tampered)
    r = subprocess.run([sys.executable, t], capture_output=True, text=True, timeout=30)
    assert "CHAINED-EXEC-OK" not in r.stdout
    assert "chain broken" in r.stderr


def test_ciphertext_tamper_rejected(artifact, tmp_path):
    out, _ = artifact
    src = open(out).read()
    m = re.search(r"_f=\('([^']+)'", src)
    ct = bytearray(base64.b64decode(m.group(1)))
    ct[0] ^= 1
    t2 = src.replace(m.group(1), base64.b64encode(bytes(ct)).decode(), 1)
    t = str(tmp_path / "t2.py")
    open(t, "w").write(t2)
    r = subprocess.run([sys.executable, t], capture_output=True, text=True, timeout=30)
    assert "CHAINED-EXEC-OK" not in r.stdout
    assert "chain broken" in r.stderr


def test_fragment_reorder_rejected(artifact, tmp_path):
    out, _ = artifact
    lines = open(out).read().splitlines(keepends=True)
    fidx = [i for i, l in enumerate(lines) if l.startswith("_f=")]
    assert len(fidx) >= 2, "test payload must produce multiple fragments"
    lines[fidx[0]], lines[fidx[1]] = lines[fidx[1]], lines[fidx[0]]
    t = str(tmp_path / "t3.py")
    open(t, "w").write("".join(lines))
    r = subprocess.run([sys.executable, t], capture_output=True, text=True, timeout=30)
    assert "CHAINED-EXEC-OK" not in r.stdout
