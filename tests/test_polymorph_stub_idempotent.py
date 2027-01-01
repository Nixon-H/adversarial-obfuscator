"""polymorph_cpp_stub: same-directory rebuild idempotency + fail-closed IO.

The mutation is in-place.  Before the fix, a second build in the same
workspace injected a second layer of junk into the already-mutated file,
so emitted blob bytes depended on how many builds had run in the
workspace -- a same-seed reproducibility break requiring no transient at
all.  The fix strips prior injections before mutating; IO faults raise
SystemExit instead of shipping the unmutated stub.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import polymorph_cpp_stub

def _make_stub(nfuncs=12):
    # 15%% injection probability per brace line: enough candidate lines
    # that the fixed seed reliably injects (verified: 8 junk lines for
    # seed 42424242), so the fixed-point assertion exercises real junk.
    lines = []
    for i in range(nfuncs):
        lines += ["int fn%d() {" % i, "    return %d;" % i, "}"]
    lines += ["struct notatarget {", "    int y;", "};"]
    return "\n".join(lines) + "\n"


_STUB = _make_stub()


def _mutate_in_subprocess(workdir):
    """One mutation per subprocess: real builds are one mutation per
    process, and the entropy authority counter is process-scoped."""
    import subprocess as _sp
    driver = (
        "import sys; sys.path.insert(0, %r);"
        "import os; os.chdir(%r);"
        "from obfuscator.core.pipeline import polymorph_cpp_stub;"
        "polymorph_cpp_stub()"
    ) % (os.path.join(os.path.dirname(__file__), ".."), str(workdir))
    env = dict(os.environ)
    env["NX_BUILD_SEED"] = "42424242"
    env["TMPDIR"] = os.environ.get("TMPDIR", "/tmp")
    r = _sp.run([sys.executable, "-c", driver], capture_output=True,
                text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr[-400:]


def test_same_dir_rebuild_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stub = tmp_path / "nixon_stub.cpp"
    stub.write_text(_STUB)
    _mutate_in_subprocess(tmp_path)
    first = stub.read_text()
    assert "_jnk_" in first, "seeded injection should fire on this stub"
    _mutate_in_subprocess(tmp_path)
    second = stub.read_text()
    assert first == second, (
        "re-mutation must be a fixed point: the strip-then-inject pass "
        "must remove exactly what a previous pass added")
    _mutate_in_subprocess(tmp_path)
    assert stub.read_text() == first


def test_strip_preserves_user_content(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stub = tmp_path / "nixon_stub.cpp"
    stub.write_text(_STUB)
    polymorph_cpp_stub()
    for line in _STUB.splitlines():
        assert line in stub.read_text()


def test_read_fault_fails_closed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stub = tmp_path / "nixon_stub.cpp"
    stub.write_text(_STUB)
    real_open = open

    def broken_open(path, *a, **k):
        if str(path).endswith("nixon_stub.cpp") and "r" in str(a[0] if a else k.get("mode", "r")):
            raise OSError(24, "too many open files")
        return real_open(path, *a, **k)

    import builtins
    monkeypatch.setattr(builtins, "open", broken_open)
    with pytest.raises(SystemExit):
        polymorph_cpp_stub()


def test_missing_stub_is_noop(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    polymorph_cpp_stub()  # must not raise
    assert not (tmp_path / "nixon_stub.cpp").exists()
