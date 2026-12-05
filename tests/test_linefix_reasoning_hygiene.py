"""LA-138/139 regression pins: reasoning-loop insertion preserves docstrings
and allocates collision-free trap names."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_docstring_survives():
    from obfuscator.reasoning_traps import ReasoningLoopInjector
    src = ('def target(x):\n    """Docs."""\n    y = x + 1\n    return y\n'
           'def other(z):\n    return z\n')
    tree = ast.parse(src)
    out = ReasoningLoopInjector(seed=42).inject_loop(tree, depth=3)
    ast.fix_missing_locations(out)
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["target"].__doc__ == "Docs."


def test_trap_names_unique():
    from obfuscator.reasoning_traps import ReasoningLoopInjector
    src = "def victim(a):\n    return a + 1\ndef second(b):\n    return b\n"
    tree = ast.parse(src)
    out = ReasoningLoopInjector(seed=42).inject_loop(tree, depth=3)
    names = [n.name for n in ast.walk(out)
             if isinstance(n, ast.FunctionDef) and n.name.startswith("_nx_trap_")]
    assert len(names) == len(set(names))


def test_semantics_preserved():
    from obfuscator.reasoning_traps import ReasoningLoopInjector
    src = "def victim(a):\n    return a + 1\n"
    tree = ast.parse(src)
    out = ReasoningLoopInjector(seed=42).inject_loop(tree, depth=3)
    ast.fix_missing_locations(out)
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["victim"](1) == 2


def test_collision_avoidance_logic_present():
    src = open(os.path.join(REPO, "obfuscator", "reasoning_traps.py")).read()
    assert "unable to allocate collision-free trap name" in src
    assert "LA-138" in src
