"""LA-218 regression pins: bogus exception wrapping keeps the function
docstring outside the try — __doc__ survives and behavior is unchanged."""
import sys, os, ast, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = '''def f(x):
    """Compute the thing."""
    y = x + 1
    z = y * 2
    return z
'''


def _wrapped():
    from obfuscator.core.transforms import BogusExceptionHandler
    for seed in range(30):
        random.seed(seed)
        gen = BogusExceptionHandler()
        out = gen.visit(ast.parse(SRC))
        ast.fix_missing_locations(out)
        if gen.wrap_count:
            return ast.unparse(out)
    raise AssertionError("wrap never fired")


def test_docstring_survives_wrapping():
    text = _wrapped()
    ns = {}
    exec(compile(text, "<t>", "exec"), ns)
    assert ns["f"].__doc__ == "Compute the thing."


def test_behavior_unchanged():
    text = _wrapped()
    ns = {}
    exec(compile(text, "<t>", "exec"), ns)
    assert ns["f"](3) == 8


def test_wrap_still_fires():
    from obfuscator.core.transforms import BogusExceptionHandler
    fired = False
    for seed in range(30):
        random.seed(seed)
        gen = BogusExceptionHandler()
        gen.visit(ast.parse(SRC))
        if gen.wrap_count:
            fired = True
            break
    assert fired
