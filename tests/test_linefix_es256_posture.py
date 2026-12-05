"""LA-140 regression pins: ES256 must not overclaim side-channel resistance —
the honest contract documents the pure-Python variable-time limitation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_no_side_channel_overclaim_webpush():
    src = open(os.path.join(REPO, "obfuscator", "webpush.py")).read()
    idx = src.index("def es256_sign")
    doc_region = src[idx:idx + 1800]
    assert "reproducible and side-channel-resistant" not in doc_region
    assert "NOT" in doc_region and "side-channel" in doc_region


def test_cloudflare_copy_discloses():
    src = open(os.path.join(REPO, "obfuscator", "cloudflare_remote.py")).read()
    idx = src.index("def _wp_es256_sign")
    doc_region = src[idx:idx + 1200]
    assert "NOT side-channel-resistant" in doc_region


def test_signatures_still_correct_and_deterministic():
    from obfuscator.webpush import es256_sign
    import base64
    def b64u(raw):
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    kb = b64u((12345678901234567890).to_bytes(32, "big"))
    sig1 = es256_sign(kb, b"test message")
    sig2 = es256_sign(kb, b"test message")
    assert sig1 == sig2 and len(sig1) == 64
