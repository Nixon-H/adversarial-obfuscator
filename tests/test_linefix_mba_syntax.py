"""LA-364 regression pin: generated novel-MBA code must be syntactically
valid, executable Python."""
import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import scripts.compiler_mutation as cm  # noqa: E402


def _engine():
    for name in dir(cm):
        obj = getattr(cm, name)
        if inspect.isclass(obj) and hasattr(obj, "generate_novel_mba_formula"):
            try:
                return obj()
            except TypeError:
                inst = obj.__new__(obj)
                inst.mba_cache = {}
                return inst
    raise AssertionError("no engine class with generate_novel_mba_formula")


def test_generated_mba_compiles_and_executes():
    eng = _engine()
    for seed, complexity in ((1, 1), (7, 2), (42, 5), (0, 0)):
        code = eng.generate_novel_mba_formula(seed, complexity)
        compile(code, "<mba>", "exec")  # must not raise SyntaxError
        ns = {}
        exec(compile(code, "<mba>", "exec"), ns)
        fn = ns["mba_%d" % seed]
        assert fn(1, 2, 3, 4) is not None


def test_no_parenthesized_assignment_shape():
    eng = _engine()
    code = eng.generate_novel_mba_formula(1, 1)
    # the invalid construction: assignments inside a parenthesized expr
    assert "(((t0" not in code
    assert "\n  return " in code
