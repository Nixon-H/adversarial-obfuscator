"""LA-220 regression pins: temporal-redundancy implementation names never
collide with payload bindings — deterministic escalation, no-collision path
unchanged."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

COLLIDE = '''def foo():
    return 1 + 1

def foo_impl():
    return 100 * 2

print(foo(), foo_impl())
'''

PLAIN = '''def bar():
    return 1 + 1

print(bar())
'''


def test_collision_payload_survives():
    import io, contextlib
    from obfuscator.core.transforms import TemporalRedundancyWrapper
    gen = TemporalRedundancyWrapper()
    out = gen.visit(ast.parse(COLLIDE))
    ast.fix_missing_locations(out)
    text = ast.unparse(out)
    assert gen.wrapped, "nothing wrapped — pin is vacuous"
    compile(text, "<t>", "exec")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(text, {})
    assert buf.getvalue().strip() == "2 200"


def test_collision_escalates_spelling():
    from obfuscator.core.transforms import TemporalRedundancyWrapper
    out = TemporalRedundancyWrapper().visit(ast.parse(COLLIDE))
    text = ast.unparse(out)
    assert "foo_impl1" in text or "foo_impl2" in text


def test_no_collision_standard_spelling():
    from obfuscator.core.transforms import TemporalRedundancyWrapper
    out = TemporalRedundancyWrapper().visit(ast.parse(PLAIN))
    text = ast.unparse(out)
    assert "bar_impl" in text
    assert "bar_impl1" not in text


def test_wrapped_behavior_correct():
    import io, contextlib
    from obfuscator.core.transforms import TemporalRedundancyWrapper
    out = TemporalRedundancyWrapper().visit(ast.parse(PLAIN))
    ast.fix_missing_locations(out)
    text = ast.unparse(out)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(text, "<t>", "exec"), {})
    assert buf.getvalue().strip() == "2"
