"""LA-126 regression pins: timing checks live in try/finally so return,
break, and exception paths cannot bypass them."""
import sys, os, ast, io, contextlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_check_in_finally():
    from obfuscator.timing_traps import inject_timing_checks
    out = inject_timing_checks("def work():\n    return 1\n", {"timing_threshold": 1})
    tree = ast.parse(out)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "work")
    trys = [n for n in fn.body if isinstance(n, ast.Try)]
    assert trys and trys[0].finalbody, "check must be in a finally block"


def test_return_path_cannot_bypass():
    from obfuscator.timing_traps import inject_timing_checks
    out = inject_timing_checks("def work():\n    return 1\n", {"timing_threshold": 1})
    ns = {}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(out, "<t>", "exec"), ns)
        ns["work"]()
    assert "degradation" in buf.getvalue(), "return bypassed the timing check"


def test_normal_path_still_works():
    from obfuscator.timing_traps import inject_timing_checks
    out = inject_timing_checks("def work():\n    return 42\n", {"timing_threshold": 10**12})
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["work"]() == 42, "generous threshold must preserve normal semantics"
