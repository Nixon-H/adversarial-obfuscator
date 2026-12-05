"""LA-125 regression pins: affine auto-selection must respect the unsigned
64-bit range contract, not just the integer type."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_out_of_range_constant_not_selected():
    import obfuscator.dataflow as df
    tree = ast.parse("API_KEY = 1180591620717411303424\nprint(API_KEY)")
    assert df._auto_detect_sensitive_vars(tree) == []


def test_valid_constant_still_selected_and_correct():
    import obfuscator.dataflow as df
    import io, contextlib
    tree = ast.parse("API_KEY = 12345\nprint(API_KEY + 1)")
    sel = df._auto_detect_sensitive_vars(tree)
    assert sel == ["API_KEY"]
    out = df.encode_variables_affine(tree, sel, b"s" * 32)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(ast.fix_missing_locations(out), "<t>", "exec"), {})
    assert buf.getvalue().strip() == "12346"


def test_string_and_float_still_excluded():
    import obfuscator.dataflow as df
    for code in ['API_KEY = "secret"', "API_KEY = 1.5"]:
        tree = ast.parse(code + "\nprint(API_KEY)")
        assert df._auto_detect_sensitive_vars(tree) == []
