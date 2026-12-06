"""LA-343 regression pins: _unescape_c must decode standard C escapes to
their intended bytes — the encrypt/decrypt round trip corrupts string
contents when the decoder is wrong."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.c_transform import _unescape_c  # noqa: E402


def test_simple_escapes_full_set():
    assert _unescape_c(r"\a") == bytes([7])
    assert _unescape_c(r"\b") == bytes([8])
    assert _unescape_c(r"\f") == bytes([12])
    assert _unescape_c(r"\v") == bytes([11])
    assert _unescape_c(r"\?") == b"?"
    assert _unescape_c(r"\'") == b"'"
    assert _unescape_c(r"\n") == bytes([10])
    assert _unescape_c(r"\t") == bytes([9])
    assert _unescape_c(r"\r") == bytes([13])
    assert _unescape_c(r"\\") == bytes([92])
    assert _unescape_c(r'\"') == b'"'


def test_octal_one_two_three_digits():
    assert _unescape_c(r"\0") == bytes([0])
    assert _unescape_c(r"\1") == bytes([1])
    assert _unescape_c(r"\12") == bytes([0o12])
    assert _unescape_c(r"\123") == bytes([0o123])
    # greedy cap at 3 digits: \1234 is \123 then literal '4'
    assert _unescape_c(r"\1234") == bytes([0o123]) + b"4"


def test_hex_variable_length():
    assert _unescape_c(r"\x41") == b"A"
    assert _unescape_c(r"\x4") == bytes([4])
    # greedy per the C standard, truncated to a byte like gcc/clang
    assert _unescape_c(r"\x4142") == bytes([0x42])


def test_non_escape_bytes_passthrough():
    assert _unescape_c("hello world") == b"hello world"
    assert _unescape_c("") == b""


def test_no_literal_letters_for_standard_escapes():
    """The core corruption witness: before the fix `\a` decoded to the
    two literal bytes backslash+'a' (or just 'a'), never 0x07 — the
    encrypted round trip then preserved the WRONG bytes."""
    decoded = _unescape_c(r"\a\b\f\v")
    assert decoded == bytes([7, 8, 12, 11])
    assert b"a" not in decoded and b"\\" not in decoded


def test_unknown_escape_drops_backslash_like_compilers():
    # gcc/clang: unknown escapes keep the character, drop the backslash
    assert _unescape_c(r"\8") == b"8"
