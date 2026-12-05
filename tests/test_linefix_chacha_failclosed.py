"""LA-213 regression pins: a requested chacha20 string-protection mode never
silently downgrades to XOR and never emits a dangling-variable artifact —
both failure classes raise."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_normal_operation_end_to_end():
    """Feature preserved: normal chacha operation yields a working artifact."""
    from obfuscator.core.transforms import StringLiteralObfuscator
    slo = StringLiteralObfuscator(mode="chacha20")
    tree = ast.parse('x = "secret-one"\ny = "secret-two"\nprint(x, y)\n')
    out = slo.visit(tree)
    ast.fix_missing_locations(out)
    text = slo.get_preamble() + "\n" + ast.unparse(out)
    compile(text, "<t>", "exec")
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(text, {})
    assert buf.getvalue().strip() == "secret-one secret-two"


def test_encrypt_failure_raises_not_dangles():
    from obfuscator.core.transforms import StringLiteralObfuscator
    slo = StringLiteralObfuscator(mode="chacha20")
    slo.visit(ast.parse('x = "secret-one"\n'))
    def boom(*a, **k):
        raise RuntimeError("simulated crypto failure")
    slo._session["encrypt"] = boom
    try:
        slo.get_preamble()
        raise AssertionError("no refusal")
    except RuntimeError as exc:
        assert "encryption failed" in str(exc) or "dangling" in str(exc)


def test_emit_failure_never_downgrades_to_xor():
    from obfuscator.core.transforms import StringLiteralObfuscator
    import obfuscator.string_crypto as sc
    slo = StringLiteralObfuscator(mode="chacha20")
    slo.visit(ast.parse('x = "secret-one"\n'))
    real = sc.emit_decoder_source
    def broken(*a, **k):
        raise RuntimeError("emit broke")
    sc.emit_decoder_source = broken
    try:
        try:
            slo.get_preamble()
            raise AssertionError("silent downgrade persists")
        except RuntimeError as exc:
            assert "downgrade" in str(exc)
    finally:
        sc.emit_decoder_source = real


def test_xor_mode_explicit_optin_still_working():
    """The legacy XOR path remains available as an explicit opt-in."""
    from obfuscator.core.transforms import StringLiteralObfuscator
    slo = StringLiteralObfuscator(mode="xor")
    assert getattr(slo, "mode", "xor") == "xor"
    tree = ast.parse('x = "plain"\n')
    out = slo.visit(tree)
    ast.fix_missing_locations(out)
    text = slo.get_preamble() + "\n" + ast.unparse(out)
    compile(text, "<t>", "exec")
    ns = {}
    exec(text, ns)
    assert ns["x"] == "plain"
