"""LA-161 regression pins: hex_decode handles uppercase/mixed case correctly
and fails controlled on malformed input."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _hx():
    from obfuscator.algo_templates import _REAL_ALGO_SOURCES
    ns = {}
    exec(_REAL_ALGO_SOURCES["hex_decode"].format(name="hx"), ns)
    return ns["hx"]


def test_uppercase_correct():
    assert _hx()("DEADBEEF") == bytes.fromhex("deadbeef")


def test_mixed_correct():
    assert _hx()("aA09fF") == bytes.fromhex("aA09fF")


def test_lowercase_unchanged():
    assert _hx()("0123456789abcdef") == bytes.fromhex("0123456789abcdef")


def test_odd_length_controlled_error():
    import pytest
    with pytest.raises(ValueError):
        _hx()("abc")


def test_invalid_digits_controlled_error():
    import pytest
    with pytest.raises(ValueError):
        _hx()("zz")
