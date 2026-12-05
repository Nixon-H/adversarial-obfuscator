"""LA-188/189 regression pins: docstrings survive string encoding
structurally; binary scanning covers 32/16-bit representations deduplicated."""
import sys, os, ast, struct
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_docstrings_not_rewritten_by_encoder():
    import obfuscator.provenance as prov
    src = '"""module doc"""\n\ndef f():\n    """fn doc"""\n    return 1\n'
    tree = ast.parse(src)
    out = prov.encode_sensitive_strings(tree, b"seed")
    first = out.body[0]
    assert isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
    fn = next(n for n in out.body if isinstance(n, ast.FunctionDef))
    assert isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant)


def test_encoded_strings_still_roundtrip():
    import io, contextlib
    import obfuscator.provenance as prov
    src = 'x = "https://api.example.com/key"\nprint(x)\n'
    out = prov.encode_sensitive_strings(ast.parse(src), b"seed")
    text = ast.unparse(out)
    compile(text, "<t>", "exec")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(text, {})
    assert buf.getvalue().strip() == "https://api.example.com/key"


def test_binary_scanner_catches_32bit(tmp_path):
    import obfuscator.provenance as prov
    items = [(v, n) for v, n in prov._ALGORITHMIC_CONSTANTS.items() if 256 < v < 2**31]
    val, name = items[0]
    blob = b"\x00" * 64 + struct.pack("<I", val) + b"\x00" * 64
    p = tmp_path / "blob.bin"
    p.write_bytes(blob)
    res = prov.verify_provenance(str(p))
    assert any(name in w for w in res["warnings"])
    count = sum(1 for w in res["warnings"] if name in w)
    assert count == 1
