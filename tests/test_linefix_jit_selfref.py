"""LA-214 regression pins: dynamic-code wrappers never rewrite self-referential
functions — the per-call re-creation cannot round-trip recursion, mutable
function attributes, identity, or globals() use."""
import sys, os, ast, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _drive(src, seed):
    from obfuscator.core.transforms import DynamicCodeGenerator
    random.seed(seed)
    out = DynamicCodeGenerator().visit(ast.parse(src))
    ast.fix_missing_locations(out)
    return ast.unparse(out)


def test_self_attribute_mutation_never_rewritten():
    src = ('def counter(x):\n    counter.n = getattr(counter, "n", 0) + 1\n'
           '    y = x\n    return counter.n\n')
    assert not any("_ns" in _drive(src, seed) for seed in range(30))


def test_recursion_never_rewritten():
    src = ("def fib(n):\n    if n < 2:\n        return n\n"
           "    return fib(n - 1) + fib(n - 2)\n")
    assert not any("_ns" in _drive(src, seed) for seed in range(30))


def test_globals_use_never_rewritten():
    src = "def track(x):\n    g = globals()\n    y = x * 1\n    return y\n"
    assert not any("_ns" in _drive(src, seed) for seed in range(30))


def test_plain_functions_still_rewrite_and_behave():
    src = "def add(a, b):\n    x = a + b\n    y = x * 2\n    return x\n"
    rewritten = None
    for seed in range(30):
        t = _drive(src, seed)
        if "_ns" in t:
            rewritten = t
            break
    assert rewritten is not None, "feature regressed: plain function never rewrites"
    ns = {}
    exec(compile(rewritten, "<t>", "exec"), ns)
    assert ns["add"](2, 3) == 5


def test_self_attribute_semantics_preserved_when_bailed():
    src = ('def counter(x):\n    counter.n = getattr(counter, "n", 0) + 1\n'
           "    y = x\n    return counter.n\n")
    t = _drive(src, 1)
    ns = {}
    exec(compile(t, "<t>", "exec"), ns)
    assert ns["counter"](1) == 1
    assert ns["counter"](1) == 2
