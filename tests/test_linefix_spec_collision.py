"""LA-168 regression pins: speculation gadget names never collide with
payload bindings — minting escalates deterministically, and the
no-collision path keeps its standard spellings."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _exec_transformed(source, seed=1):
    import io, contextlib
    import obfuscator.speculation_obfuscation as so
    out = so.SpeculationObfuscator(seed=seed).visit(ast.parse(source))
    ast.fix_missing_locations(out)
    text = ast.unparse(out)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(text, {})
    return buf.getvalue().strip().splitlines(), text


def test_payload_spec_bindings_survive():
    src = '''
_spec_train_0 = 42
def target(x):
    if x > 0:
        return x + _spec_train_0
    return 0

print(target(5))
print(_spec_train_0)
'''
    lines, text = _exec_transformed(src)
    assert lines == ["47", "42"]


def test_no_collision_keeps_standard_names():
    src = "def t(x):\n    if x:\n        return 1\n    return 0\n"
    _, text = _exec_transformed(src)
    assert "_spec_train_0" in text or "_spec_guard_t" in text


def test_reserved_collection_covers_defs_and_args():
    import obfuscator.speculation_obfuscation as so
    src = "_spec_arr_0 = 1\ndef f(_spec_idx_0):\n    return _spec_idx_0\n"
    obf = so.SpeculationObfuscator(seed=1)
    obf.visit(ast.parse(src))
    assert "_spec_arr_0" in obf._reserved and "_spec_idx_0" in obf._reserved
