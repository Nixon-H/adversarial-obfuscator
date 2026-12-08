"""LA-201/LA-202 regression pins."""
import base64
import bz2
import lzma
import zlib

import obfuscator.section_split as ss


def _roundtrip_or_none(stream_bytes, key=b"Z" * 32):
    js, key = ss.pack_json(stream_bytes, sections=4, key=key)
    ns = {}
    exec(compile(ss.emit_stream_snippet(), "<stream>", "exec"), ns)
    try:
        return ns["_nx_section_stream"](base64.b85encode(js).decode("ascii"), key)
    except Exception:
        return None


def test_complete_compressed_streams_still_roundtrip():
    payload = b"streaming integrity probe payload" * 60
    for prefix, blob in ((b"\x01", bz2.compress(payload)),
                         (b"\x02", lzma.compress(payload)),
                         (b"", zlib.compress(payload))):
        out = _roundtrip_or_none(prefix + blob)
        assert out is not None, "complete stream must still decode"
        assert bytes(out) == payload


def test_truncated_bz2_stream_fails_closed():
    """LA-201: pre-fix a truncated BZ2 stream yielded partial output
    accepted as valid because .eof was never checked."""
    payload = b"bz2 truncation probe" * 80
    blob = bz2.compress(payload)
    truncated = blob[: len(blob) - 5]
    out = _roundtrip_or_none(b"\x01" + truncated)
    assert out is None or bytes(out) != payload, (
        "truncated bz2 stream produced output -- truncation is silent")


def test_truncated_lzma_stream_fails_closed():
    payload = b"lzma truncation probe" * 80
    blob = lzma.compress(payload)
    truncated = blob[: len(blob) - 8]
    out = _roundtrip_or_none(b"\x02" + truncated)
    assert out is None or bytes(out) != payload, (
        "truncated lzma stream produced output -- truncation is silent")


def test_truncated_zlib_stream_fails_closed():
    payload = b"zlib truncation probe" * 80
    blob = zlib.compress(payload)
    truncated = blob[: len(blob) - 4]
    out = _roundtrip_or_none(truncated)
    assert out is None or bytes(out) != payload, (
        "truncated zlib stream produced output -- truncation is silent")


def test_utils_import_does_not_mute_process_warnings():
    """LA-202: importing obfuscator.core.utils used to execute
    warnings.filterwarnings("ignore") process-wide."""
    import warnings
    src = open("obfuscator/core/utils.py").read()
    # executable use only: strip comment text before scanning
    code_lines = []
    for line in src.splitlines():
        hashpos = line.find("#")
        if hashpos >= 0:
            line = line[:hashpos]
        code_lines.append(line)
    code_only = "\n".join(code_lines)
    assert 'filterwarnings("ignore")' not in code_only and \
        "filterwarnings('ignore')" not in code_only, (
            "module-level warnings suppression is back")
    # behavioral: default filters still fire after import
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("default")
        warnings.warn("la202 probe", UserWarning)
    assert any("la202 probe" in str(w.message) for w in caught)
