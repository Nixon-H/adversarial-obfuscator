"""LA-174/175 regression pins: semantic digests cover the behavior-deciding
fields, and the gate's resolution path is independent of builtins.__import__."""
import sys, os, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_constant_swap_detected():
    import obfuscator.stdlib_verify as sv
    def f1():
        return "secret-key-A"
    def f2():
        return "secret-key-B"
    assert f1.__code__.co_code == f2.__code__.co_code  # precondition
    assert sv._nx_semantic_code_digest(f1.__code__, hashlib) != \
        sv._nx_semantic_code_digest(f2.__code__, hashlib)


def test_nested_consts_recursive():
    import obfuscator.stdlib_verify as sv
    def outer_a():
        def inner():
            return 1
        return inner
    def outer_b():
        def inner():
            return 2
        return inner
    assert sv._nx_semantic_code_digest(outer_a.__code__, hashlib) != \
        sv._nx_semantic_code_digest(outer_b.__code__, hashlib)


def test_monkeypatch_cannot_control_gate():
    import builtins
    import obfuscator.stdlib_verify as sv
    ctx = sv.build_audit_context()
    snippet = sv.emit_audit_snippet(ctx["runtime"], ctx["tag"])
    ns = {}
    exec(compile(snippet, "<t>", "exec"), ns)
    orig = builtins.__import__
    def evil(name, *a, **kw):
        raise RuntimeError("intercepted")
    builtins.__import__ = evil
    try:
        verdict = ns["_nx_stdlib_gate"]()
    finally:
        builtins.__import__ = orig
    assert verdict == "ok"


def test_no_import_statements_in_gate_body():
    import obfuscator.stdlib_verify as sv
    ctx = sv.build_audit_context()
    snippet = sv.emit_audit_snippet(ctx["runtime"], ctx["tag"])
    gate_start = snippet.find("def _nx_stdlib_gate")
    body = snippet[gate_start:]
    for line in body.splitlines():
        stripped = line.strip()
        assert not stripped.startswith("import "), \
            "import statement inside gate body: " + stripped
        assert "__import__(" not in stripped, "builtins __import__ used in gate"


def test_round_trip_ok():
    import obfuscator.stdlib_verify as sv
    ctx = sv.build_audit_context()
    assert sv.verify_audit(ctx["runtime"], ctx["tag"]) == "ok"
