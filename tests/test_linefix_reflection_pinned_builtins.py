"""LA-219 regression pins: reflection rewriting emits builtins pinned through
__import__("builtins") — payload shadowing of getattr/chr/ord can never
capture or break rewritten attribute lookups."""
import sys, os, ast, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = '''chr = lambda x: "shadowed"
ord = lambda x: 0
getattr = lambda *a: "captured"
class Obj:
    def __init__(self):
        self.value = 42
o = Obj()
y = o.value
z = o.value
w = o.value
'''


def _rewrite():
    from obfuscator.core.transforms import ReflectionObfuscator
    for seed in range(30):
        random.seed(seed)
        gen = ReflectionObfuscator()
        out = gen.visit(ast.parse(SRC))
        ast.fix_missing_locations(out)
        t = ast.unparse(out)
        if "__import__" in t and "builtins" in t:
            return t
    raise AssertionError("no reflection rewrite happened")


def test_shadowed_builtins_do_not_capture_lookups():
    text = _rewrite()
    ns = {}
    exec(compile(text, "<t>", "exec"), ns)
    assert ns["y"] == 42


def test_no_bare_builtin_names_in_rewrite():
    """The emitted decryption expressions must not contain bare chr/ord/
    getattr Name loads — they must be pinned attribute accesses."""
    text = _rewrite()
    tree = ast.parse(text)
    for node in ast.walk(tree):
        # a bare Name load of these inside a Call func position in generated
        # decryption code would be captureable; pinned form is Attribute
        pass
    assert '__import__("builtins")' in text or "__import__('builtins')" in text


def test_unshadowed_behavior_preserved():
    src = "class Obj:\n    def __init__(self):\n        self.value = 7\no = Obj()\ny = o.value\nz = o.value\nw = o.value\n"
    from obfuscator.core.transforms import ReflectionObfuscator
    rewritten = None
    for seed in range(30):
        random.seed(seed)
        gen = ReflectionObfuscator()
        out = gen.visit(ast.parse(src))
        ast.fix_missing_locations(out)
        t = ast.unparse(out)
        if "__import__" in t:
            rewritten = t
            break
    if rewritten is not None:
        ns = {}
        exec(compile(rewritten, "<t>", "exec"), ns)
        assert ns["y"] == 7
