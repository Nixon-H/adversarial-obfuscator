"""LA-145 regression pins: integer diversification must produce real
structural diversity with exact values, not representationally-inert radix noise."""
import ast
import random
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.rep_diversify import RepDiversifier


def _forms_and_values(v, trials=80):
    rng = random.Random(0)
    class T: pass
    t = T(); t.rng = rng
    bound = RepDiversifier._int_form.__get__(t)
    forms, values = set(), []
    for trial in range(trials):
        rng.seed(trial)
        out = bound(v)
        forms.add(type(out).__name__)
        node = out if isinstance(out, ast.AST) else ast.Constant(value=out)
        expr = ast.fix_missing_locations(ast.Expression(node))
        values.append(eval(compile(expr, "<t>", "eval")))
    return forms, values


def test_xor_split_exact_for_all_ints():
    for v in (42, -7, 2 ** 40, -(2 ** 40), 255):
        _forms, values = _forms_and_values(v)
        assert all(x == v for x in values)


def test_real_structural_diversity():
    # the LA-145 defect: the radix branch produced the SAME Constant node,
    # so no structural diversity resulted.  Non-trivial ints must sometimes
    # become operator trees.
    forms, _values = _forms_and_values(42)
    assert "BinOp" in forms


def test_xor_form_present_and_correct_shape():
    rng = random.Random(0)
    class T: pass
    t = T(); t.rng = rng
    bound = RepDiversifier._int_form.__get__(t)
    saw_xor = False
    for trial in range(200):
        rng.seed(trial)
        out = bound(42)
        if isinstance(out, ast.BinOp) and isinstance(out.op, ast.BitXor):
            saw_xor = True
            # a ^ (v ^ a) == v is the exactness invariant
            a = out.left.value
            b = out.right.value
            assert a ^ b == 42
    assert saw_xor, "xor-split form never appeared in 200 trials"
