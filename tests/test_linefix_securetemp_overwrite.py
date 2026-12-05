"""LA-129 regression pins: secure-temp cleanup must overwrite content before
unlinking, not leave bytes recoverable in filesystem blocks."""
import sys, os, inspect
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_snippet():
    import obfuscator.secure_temp as st
    fns = [n for n, f in inspect.getmembers(st, inspect.isfunction)
           if 'snippet' in n or 'emit' in n]
    snippet = getattr(st, fns[0])()
    compile(snippet, "<snip>", "exec")
    ns = {}
    exec(compile(snippet, "<snip>", "exec"), ns)
    return snippet, ns


def test_cleanup_overwrites_before_unlink():
    snippet, _ = _load_snippet()
    assert "_nx_overwrite_file" in snippet
    idx_over = snippet.index("_nx_overwrite_file(_nx_p)")
    idx_unlink = snippet.index("_nx_os.unlink(_nx_p)", idx_over)
    assert idx_over < idx_unlink


def test_overwrite_zeroes_content():
    _, ns = _load_snippet()
    path = ns["_nx_secure_write"](b"SECRET" * 100, ".bin")
    size = len(b"SECRET" * 100)
    ns["_nx_overwrite_file"](path)
    with open(path, "rb") as fh:
        assert fh.read() == b"\x00" * size
    os.unlink(path)


def test_overwrite_discloses_media_limits():
    src = open(os.path.join(REPO, "obfuscator", "secure_temp.py")).read()
    assert "copy-on-write or wear-levelled" in src or "wear-levelled" in src
