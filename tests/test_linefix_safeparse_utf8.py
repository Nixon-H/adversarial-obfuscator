"""LA-1083: valid UTF-8 evidence must survive invalid bytes byte-exact.

extract_strings latin-1-decoded the WHOLE run when any byte in it was
invalid UTF-8, turning valid identifiers and secrets in the same run
into mojibake that evades exact needle matching.  The primary decoding
is now UTF-8 with errors="replace" (valid sequences byte-exact, bad
bytes become U+FFFD); runs that are not valid UTF-8 additionally yield
their latin-1 decoding as a SEPARATE candidate -- the probe stays
deliberately over-inclusive without any decoding corrupting another.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench.safe_parse import extract_strings


def _mixed_run_blob():
    # \x80 is inside the regex continuation class yet invalid as a stray
    # UTF-8 byte -- exactly the corruption shape the finding describes.
    run = "café_xval".encode() + b"\x80" + "secrét_key".encode()
    return b"\x00\x00" + run + b"\x00\x00"


def test_valid_utf8_preserved_byte_exact_around_bad_byte():
    res = extract_strings(_mixed_run_blob(), min_len=8)
    assert res, "no strings extracted at all"
    primary = res[0]
    assert "café_xval" in primary
    assert "secrét_key" in primary
    assert "\ufffd" in primary, "the invalid byte must be visibly replaced"


def test_latin1_is_separate_candidate_not_corruption():
    res = extract_strings(_mixed_run_blob(), min_len=8)
    # the primary must NOT be mojibake: latin-1 decoding of café yields
    # 'cafÃ©' -- its presence in the primary is the exact failure shape.
    assert "cafÃ©" not in res[0]
    # over-inclusive doctrine: a latin-1 candidate exists separately
    assert any("cafÃ©" in r for r in res[1:]), \
        "the latin-1 decoding must survive as its own candidate"


def test_pure_utf8_run_yields_single_exact_string():
    run = "pure_ütf8_identifier".encode()
    res = extract_strings(b"\x00" + run + b"\x00", min_len=8)
    assert res == ["pure_ütf8_identifier"]
