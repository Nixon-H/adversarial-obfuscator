"""LA-162 regression pins: function-intent renaming rewrites Global/Nonlocal
declarations consistently with the renamed targets."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = '''
counter = 0

def bump():
    global counter
    counter += 1
    return counter

def use_global_in_nested():
    def inner():
        global bump
        bump()
    inner()
'''


def test_global_declarations_rewritten():
    from obfuscator.function_intent import FunctionIntentObfuscator
    tree = ast.parse(SRC)
    inst = FunctionIntentObfuscator()
    out = inst.obfuscate_intent(tree)
    renames = dict(inst._name_map)
    for g in [n for n in ast.walk(out) if isinstance(n, ast.Global)]:
        for name in g.names:
            for orig, new in renames.items():
                assert name != orig or orig == new, \
                    "declaration diverged from renamed target"


def test_semantics_preserved():
    from obfuscator.function_intent import FunctionIntentObfuscator
    tree = ast.parse(SRC)
    inst = FunctionIntentObfuscator()
    out = inst.obfuscate_intent(tree)
    ns = {}
    exec(compile(out, "<obf>", "exec"), ns)
    fns = [n.name for n in out.body if isinstance(n, ast.FunctionDef)]
    for fn in fns:
        ns[fn]()
    assert ns.get("counter", 0) >= 1


def test_visitors_present():
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    src = open(os.path.join(repo, "obfuscator", "function_intent.py")).read()
    assert "visit_Global" in src and "visit_Nonlocal" in src
