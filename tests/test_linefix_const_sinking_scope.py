"""LA-212 regression pins: module-constant sinking never rewrites reads that
are bound by implicit non-Store bindings — parameters, exception-handler
names, import aliases — and lambdas don't crash the scan."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _run(src):
    from obfuscator.core.transforms import ModuleConstSinking
    s = ModuleConstSinking()
    out = s.run(ast.parse(src))
    return s, ast.unparse(out)


def test_parameter_shadowing_bails():
    s, text = _run('SECRET = "module-secret"\ndef f(SECRET):\n    return SECRET\n')
    assert s.sunk == 0
    assert "SECRET = " in text


def test_shadowed_function_behavior_preserved():
    src = 'SECRET = "module-secret"\ndef f(SECRET):\n    return SECRET\n'
    s, text = _run(src)
    ns = {}
    exec(compile(text, "<t>", "exec"), ns)
    assert ns["f"]("caller-value") == "caller-value"


def test_except_handler_binding_bails():
    s, _ = _run('ERR = "x"\ndef f():\n    try:\n        pass\n    except Exception as ERR:\n        return str(ERR)\n')
    assert s.sunk == 0


def test_import_binding_bails():
    s, _ = _run('os = "not-the-module"\ndef f():\n    import os\n    return os.name\n')
    assert s.sunk == 0


def test_lambda_parameter_bails():
    s, _ = _run('KEY = "k"\nf = lambda KEY: KEY\n')
    assert s.sunk == 0


def test_lambda_body_no_crash_and_genuine_use_sinks():
    s, text = _run('KEY = "k"\nf = lambda: KEY\n')
    assert s.sunk == 1
    ns = {}
    exec(compile(text, "<t>", "exec"), ns)
    assert ns["f"]() == "k"


def test_clean_single_use_feature_preserved():
    s, text = _run('TOKEN = "abc"\ndef g():\n    return TOKEN\n')
    assert s.sunk == 1
    ns = {}
    exec(compile(text, "<t>", "exec"), ns)
    assert ns["g"]() == "abc"
