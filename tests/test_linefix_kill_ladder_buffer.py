"""LA-163 regression pins: the emitted runtime kill ladder zeroes a bare
buffer passed as the holder instead of shredding it into unwipeable ints."""
import sys, os, subprocess, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_snippet_compiles():
    from obfuscator.kill_ladder import emit_kill_snippet
    compile(emit_kill_snippet(), "<snippet>", "exec")


def test_bare_buffer_zeroed_subprocess():
    from obfuscator.kill_ladder import emit_kill_snippet
    snippet = emit_kill_snippet()
    prog = snippet + '''
import sys
import os as _o
buf = bytearray(b"SECRETKEYSECRETKEY")
_real_exit = _o._exit
def _probe(code):
    with open(sys.argv[1], "wb") as fh:
        fh.write(bytes(buf))
    _real_exit(code)
_o._exit = _probe
_nx_kill("test", buf)
'''
    out = tempfile.mktemp(suffix=".bin")
    script = tempfile.mktemp(suffix=".py")
    try:
        with open(script, "w") as f:
            f.write(prog)
        subprocess.run([sys.executable, script, out], capture_output=True, timeout=15)
        with open(out, "rb") as fh:
            final = fh.read()
        assert len(final) == 18 and all(b == 0 for b in final), \
            "key material survived the kill sweep"
    finally:
        for p in (out, script):
            if os.path.exists(p):
                os.unlink(p)


def test_holder_specialcase_present():
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    src = open(os.path.join(repo, "obfuscator", "kill_ladder.py")).read()
    # the emitted snippet must special-case bare buffers, not just the
    # build-time collector
    assert src.count("bytearray, memoryview") >= 2, \
        "emitted snippet missing the buffer special-case"


def test_buildtime_collector_unchanged():
    from obfuscator.kill_ladder import _collect_holders
    buf = bytearray(b"key")
    assert _collect_holders(buf) == [buf]
    lst = [bytearray(b"a"), bytearray(b"b")]
    assert len(_collect_holders(lst)) == 2
