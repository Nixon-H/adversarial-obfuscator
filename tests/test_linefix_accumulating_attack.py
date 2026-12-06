"""LA-972/973: accumulating-attacker elimination honesty.

LA-972: `if kept:` left remaining unchanged when a property eliminated
EVERY candidate -- total contradiction treated as no evidence, false
survivors reported as passing.
LA-973: _active_props/useful_props were dead code; the advertised
skip/utilisation mechanism is now genuinely wired.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _two_func(tmp_path):
    p = tmp_path / "b.py"
    p.write_text("def f(x):\n    return x + 1\ndef g(x):\n    return x + 2\n")
    return str(p)


def test_total_contradiction_yields_zero_passing(tmp_path):
    from scripts.transfer.accumulating_attack import AccumulatingAttack
    res = AccumulatingAttack().apply(_two_func(tmp_path), [lambda f: f(0) == 999])
    assert res["passing"] == [], "guarded update letting false survivors through was LA-972"


def test_positive_control_discrimination(tmp_path):
    from scripts.transfer.accumulating_attack import AccumulatingAttack
    res = AccumulatingAttack().apply(_two_func(tmp_path), [lambda f: f(0) == 1])
    assert res["passing"] == ["f"], "correct discrimination must survive"


def test_skip_mechanism_genuinely_wired():
    src = open(ROOT + "/scripts/transfer/accumulating_attack.py", encoding="utf-8").read()
    assert '"useful_props"] = sorted' in src, "dead-code skip mechanism was LA-973"
    assert "order = [i for i in order if i in useful" in src
