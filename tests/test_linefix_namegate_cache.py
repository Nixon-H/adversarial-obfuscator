"""LA-131 regression pins: the name-gate resolver must re-resolve at every
call so monkeypatching between calls is observed, matching Python semantics."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_no_cache_in_snippet():
    from obfuscator.name_gate import emit_gate_snippet
    src = emit_gate_snippet({"os.system": "t0"})
    assert "lru_cache" not in src


def test_monkeypatch_observed():
    from obfuscator.name_gate import emit_gate_snippet
    ns = {}
    exec(compile(emit_gate_snippet({"os.system": "t0"}), "<g>", "exec"), ns)
    import os as _os
    orig = _os.system
    try:
        assert ns["_nx_get"]("t0") is orig
        sentinel = lambda cmd: 999
        _os.system = sentinel
        assert ns["_nx_get"]("t0") is sentinel
    finally:
        _os.system = orig


def test_normal_resolution_unchanged():
    from obfuscator.name_gate import emit_gate_snippet
    ns = {}
    exec(compile(emit_gate_snippet({"open": "t1", "os.getcwd": "t2"}), "<g>", "exec"), ns)
    assert ns["_nx_get"]("t1") is open
    import os as _os
    assert ns["_nx_get"]("t2") is _os.getcwd
