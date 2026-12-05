"""LA-187 regression pin: bytes.hex separator forms survive lowering."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_shim_hex_variadic():
    import obfuscator.lowering_shim as shim
    assert shim._nxk_bytes_hex(b"\xde\xad") == "dead"
    assert shim._nxk_bytes_hex(b"\xde\xad\xbe\xef", ":") == "de:ad:be:ef"
    assert shim._nxk_bytes_hex(b"\xde\xad\xbe\xef", ":", 2) == "dead:beef"


def test_lowered_separator_form_executes():
    import io, contextlib
    import obfuscator.lowering as lw
    # escape-free construction: the payload source spells the bytes via
    # fromhex so no nested escape layers exist at all
    src = 'print(bytes.fromhex("deadbeef").hex(":"))\n'
    out, n = lw.lower_source_self_contained(src, lw.DEFAULT_ON)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(out, {})
    assert buf.getvalue().strip() == "de:ad:be:ef"
