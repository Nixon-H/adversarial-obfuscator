"""LA-198 regression pins: anti-REA generated names never collide with
payload bindings — collisions rename deterministically inside the
self-contained generated forest."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _generated_names(seed=3):
    import obfuscator.anti_rea as ar
    probe = ar.AntiReaInjector(intensity="stealth", seed=seed)
    out = probe.visit(ast.parse("x = 1\n"))
    return sorted({n.targets[0].id for n in out.body
                   if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)})


def test_payload_binding_survives_collision():
    import io, contextlib
    import obfuscator.anti_rea as ar
    names = _generated_names()
    assert names, "no generated constants discovered"
    coll = names[0]
    src = "%s = 'mine'\nx = 1\nprint(%s)\n" % (coll, coll)
    inj = ar.AntiReaInjector(intensity="stealth", seed=3)
    out = inj.visit(ast.parse(src))
    ast.fix_missing_locations(out)
    text = ast.unparse(out)
    compile(text, "<t>", "exec")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(text, {})
    assert buf.getvalue().strip() == "mine"


def test_collision_escalates_spelling():
    import obfuscator.anti_rea as ar
    names = _generated_names()
    coll = names[0]
    src = "%s = 'mine'\nx = 1\n" % coll
    inj = ar.AntiReaInjector(intensity="stealth", seed=3)
    out = inj.visit(ast.parse(src))
    text = ast.unparse(out)
    assert ("%s__nx" % coll) in text


def test_no_collision_output_unchanged_shape():
    import obfuscator.anti_rea as ar
    inj = ar.AntiReaInjector(intensity="stealth", seed=3)
    out = inj.visit(ast.parse("x = 1\n"))
    text = ast.unparse(out)
    names = _generated_names()
    assert any(n in text for n in names)
