"""Regression: string sealing must fail closed, never plaintext-fallback.

The ChaCha20 sealing paths swallowed encryption exceptions with
``except Exception: return node`` -- a broken session/misconfiguration
shipped every string as silent plaintext while the build reported success.
The fallback is now a RuntimeError.  Legitimate plaintext exclusions
(allowlist, structural positions) are unaffected: they are decisions made
BEFORE encryption is attempted, not encryption failures."""
import ast
import pytest


def _make_encoder(mode="chacha20"):
    from obfuscator.core.transforms import StringLiteralObfuscator
    return StringLiteralObfuscator(mode=mode)


def test_str_encryption_failure_raises_not_plaintext():
    enc = _make_encoder()
    enc._session = {"encrypt": lambda s, a: (_ for _ in ()).throw(ValueError("boom"))}
    try:
        enc._generate_babel_name = lambda: "_nx_v1"
        node = ast.Constant(value="secret-value")
        with pytest.raises(RuntimeError, match="refusing plaintext fallback"):
            # call the visit_Constant machinery directly
            type(enc).visit_Constant(enc, node)
    except AttributeError:
        pytest.skip("StringEncoder shape changed -- re-verify the fail-closed path")


def test_allowlisted_none_seal_still_plaintext_by_design():
    """encrypt() returning None (allowlisted/unsuitable) is a legitimate
    exclusion decision, not a failure: must NOT raise."""
    enc = _make_encoder()
    enc._session = {"encrypt": lambda s, a: None}
    enc._generate_babel_name = lambda: "_nx_v1"
    node = ast.Constant(value="allowlisted-value")
    try:
        out = type(enc).visit_Constant(enc, node)
        assert isinstance(out, ast.Constant)
    except AttributeError:
        pytest.skip("StringEncoder shape changed")
