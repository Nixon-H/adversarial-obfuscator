"""LA-179 regression pins: scope-correct homoglyph renaming.

Every case executes original and rewritten source and demands identical
output.  The class-binding and import-alias cases CRASHED with NameError
under the pre-fix globally-blind rename map."""
import sys, os, io, contextlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _rewrite(src):
    from obfuscator.adaptive_rewriter import AdaptiveRewriter
    class P:
        recommended_actions = ["strengthen_symbol_renaming"]
        def to_dict(self): return {}
    rw = AdaptiveRewriter(history_path="/tmp/la179test_hist.json", nonce=b"fixedfix")
    return rw.rewrite(P(), src)


def _exec_out(src):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(src, {})
    return buf.getvalue()


def _check(src):
    out = _rewrite(src)
    assert _exec_out(out) == _exec_out(src), \
        "renaming changed program semantics"
    return out


def test_shadowed_param_independent_binding():
    _check("""
def outer(x):
    def inner(x):
        return x * 100
    return inner(2) + x
print(outer(5))
""")


def test_closure_free_variable_consistent():
    _check("""
def outer(x):
    def inner():
        return x * 100
    return inner() + x
print(outer(5))
""")


def test_global_declaration():
    _check("""
count = 0
def bump():
    global count
    count += 1
bump(); bump()
print(count)
""")


def test_class_binding_not_orphaned():
    """Pre-fix: class name declarations were never rewritten while uses
    were — NameError.  Now declaration and uses follow one binding."""
    _check("""
class calc:
    def run(self):
        return 7
def f(calc):
    return calc
print(calc().run(), f(0))
""")


def test_import_alias_not_orphaned():
    """Pre-fix: import aliases were never rewritten while uses were."""
    _check("""
import json as parser
def f(parser):
    return parser
print(parser.dumps([1]), f(0) is None)
""")


def test_comprehension_binding():
    _check("""
def f(items):
    return [it * 2 for it in items]
print(f([1, 2, 3]))
""")


def test_class_method_param_shadowing():
    _check("""
data = 5
class C:
    def m(self, data):
        return data * 2
print(C().m(3), data)
""")


def test_lambda_param():
    _check("""
def f(x):
    return (lambda y: y + x)(10)
print(f(5))
""")


def test_renaming_actually_applies_homoglyphs():
    """The fix must not degenerate into renaming nothing: at least one
    Cyrillic substitution must appear for a renamable payload."""
    out = _rewrite("""
def compute(value):
    return value + 1
print(compute(1))
""")
    assert any(ch in out for ch in "асеорАВСЕН"), \
        "no homoglyph substitution applied — feature lost"
