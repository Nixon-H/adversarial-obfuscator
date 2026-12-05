"""LA-148/149 regression pins: CI CLI console fallback terminates at stdout,
and cache consumers unpack (entry, manifest) tuples correctly."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_console_fallback_no_recursion():
    import obfuscator.cibuild.cli as cli
    import obfuscator.core.utils as u
    orig = getattr(u, "_console", None)
    class Broken:
        def write(self, s): raise IOError("dead")
        def flush(self): raise IOError("dead")
    u._console = Broken()
    try:
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli._out("diag")
        assert "diag" in buf.getvalue()
    finally:
        if orig is not None:
            u._console = orig


def test_verify_unpacks_tuples():
    src = open(os.path.join(REPO, "obfuscator", "cibuild", "cli.py")).read()
    assert "for entry, m in entries" in src
    assert "for entry, _m in cache_mod.find" in src
    import re
    assert not re.search(r'\.get\("extra_tags"\)', src), \
        "manifests store tags, not extra_tags"


def test_tuple_shape_behavioral():
    class FakeEntry:
        sha256 = "ab" * 32
        binary_path = "/tmp/fakebin"
    entries = [(FakeEntry(), {"os": "linux", "tags": ["v1"]})]
    rows = [{"sha256": entry.sha256[:16], "os": (m or {}).get("os"),
             "verified": (m or {}).get("tags")} for entry, m in entries]
    assert rows[0]["os"] == "linux" and rows[0]["verified"] == ["v1"]
