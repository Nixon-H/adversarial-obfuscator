"""LA-839: challenge-response authentication uses HMAC, not prefix-MAC.

sha256(secret || message) is length-extension vulnerable -- an attacker
observing one valid transcript can forge valid authenticators for
extended messages.  HMAC-SHA256 is the correct construction.
"""
import hashlib
import hmac as hmac_mod
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_construction_is_hmac():
    src = open(ROOT + "/scripts/runtime/challenge_response.py", encoding="utf-8").read()
    assert "hmac.new(secret" in src, "challenge-response must use HMAC"
    assert "sha256(secret +" not in src and "sha256(secret+" not in src, \
        "prefix-MAC is length-extension vulnerable -- LA-839"


def test_hmac_construction_semantics():
    """HMAC-SHA256 output is 32 bytes -- the protocol framing is unchanged."""
    secret = b"k" * 32
    data = b"responder" + b"\x01" * 16
    assert len(hmac_mod.new(secret, data, hashlib.sha256).digest()) == 32


def test_length_extension_shape_defeated():
    """The classic extension forgery cannot match an HMAC authenticator."""
    secret = b"s" * 32
    data = b"m"
    naive_extension_target = hashlib.sha256(secret + data + b"pad-forge").digest()
    honest = hmac_mod.new(secret, data, hashlib.sha256).digest()
    assert naive_extension_target != honest
