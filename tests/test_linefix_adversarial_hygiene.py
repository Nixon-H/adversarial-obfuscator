"""LA-184 regression pins: adversarial generated names never collide with
payload bindings — prompt constants escalate, dead-code names re-roll."""
import sys, os, ast, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_prompt_constants_escalate_past_payload_bindings():
    import obfuscator.adversarial as adv
    tree = ast.parse('_nx_prompt_0 = "mine"\nx = 1\n')
    adv._inject_prompt_constants(tree, ["INJECTED"], 0)
    out = ast.unparse(tree)
    compile(out, "<t>", "exec")
    ns = {}
    exec(out, ns)
    assert ns["_nx_prompt_0"] == "mine"
    assert any(v == "INJECTED" for v in ns.values() if isinstance(v, str))


def test_module_dead_code_names_avoid_payload():
    import obfuscator.adversarial as adv
    tree = ast.parse("x = 1\n")
    adv._inject_module_dead_code(tree, random.Random(7), 3, ["{var} = {val}"])
    out = ast.unparse(tree)
    compile(out, "<t>", "exec")
    ns = {}
    exec(out, ns)
    assert ns["x"] == 1


def test_function_local_injection_preserves_locals():
    import obfuscator.adversarial as adv
    src = "def f():\n    v = 5\n    return v\nprint(f())\n"
    tree = ast.parse(src)
    adv._inject_func_dead_code(tree, random.Random(3), 2, ["{var} = {val}"], False)
    out = ast.unparse(tree)
    compile(out, "<t>", "exec")
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(out, {})
    assert buf.getvalue().strip() == "5"


def test_module_bound_names_covers_defs_args_stores():
    import obfuscator.adversarial as adv
    tree = ast.parse("a = 1\ndef f(p):\n    b = p\n    return b\n")
    names = adv._module_bound_names(tree)
    assert {"a", "f", "p", "b"} <= names
