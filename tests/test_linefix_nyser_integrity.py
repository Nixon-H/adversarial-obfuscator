"""LA-170/171 regression pins: keyed HMAC tamper evidence, qualname round-trip."""
import sys, os, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

KEY = b"build-secret-key-material-32bytes!"


def _nested_code():
    def outer():
        def nested():
            return 42
        return nested
    return outer().__code__


def test_keyed_roundtrip():
    import obfuscator.nyser as ny
    payload = ny.dumps(_nested_code(), key=KEY)
    assert ny.loads(payload, key=KEY) is not None


def test_wrong_key_fails_closed():
    import obfuscator.nyser as ny
    import pytest
    payload = ny.dumps(_nested_code(), key=KEY)
    with pytest.raises(ValueError):
        ny.loads(payload, key=b"wrong-key-wrong-key-wrong-key-32")


def test_tampered_body_fails_under_correct_key():
    import obfuscator.nyser as ny
    import pytest
    payload = bytearray(ny.dumps(_nested_code(), key=KEY))
    payload[-5] ^= 0xFF
    with pytest.raises(ValueError):
        ny.loads(bytes(payload), key=KEY)


def test_bare_mode_backward_compatible():
    import obfuscator.nyser as ny
    payload = ny.dumps(_nested_code())
    assert ny.loads(payload) is not None


def test_bare_mode_documented_as_corruption_only():
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    src = open(os.path.join(repo, "obfuscator", "nyser.py")).read()
    assert "not tamper evidence" in src
    assert "HMAC-SHA256" in src


def test_qualname_roundtrip():
    import obfuscator.nyser as ny
    code = _nested_code()
    original = getattr(code, "co_qualname", None)
    back = ny.loads(ny.dumps(code))
    if original is not None:
        assert getattr(back, "co_qualname", None) == original


def test_reconstructed_executes():
    import obfuscator.nyser as ny
    back = ny.loads(ny.dumps(_nested_code()))
    assert types.FunctionType(back, {})() == 42


def test_compare_digest_used():
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    src = open(os.path.join(repo, "obfuscator", "nyser.py")).read()
    assert "hmac.compare_digest" in src
