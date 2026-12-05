"""LA-373: dictionary structure mutation silently changed program semantics.

Only direct subscripts were rewritten while literals were encrypted:
membership tests flipped, .get() returned None, iteration yielded
encrypted keys, copies raised KeyError.  Key encryption now applies only
when EVERY use of the dict (and aliases) in its scope is a direct
subscript -- the conservative semantics-preserving rule.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _run(src_text):
    from scripts.data_obfuscation.data_protector import DataProtector
    dp = DataProtector(level=2, seed=42)
    out = dp._mutate_structures(ast.parse(src_text))
    ast.fix_missing_locations(out)
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    return ns, ast.unparse(out)


def test_pure_subscript_still_encrypted_and_correct():
    """No feature removal: eligible dicts still get encrypted keys."""
    ns, u = _run("d = {'alpha': 1}\nx = d['alpha']")
    assert ns["x"] == 1, "semantics broken in the eligible case"
    assert ".encode(" in u, "subscript rewrite missing -- encryption lost"


def test_membership_semantics_preserved():
    ns, _ = _run("d = {'a': 1}\nok = 'a' in d\nx = d['a']")
    assert ns["ok"] is True, "membership flipped -- LA-373 regression"
    assert ns["x"] == 1


def test_dot_get_semantics_preserved():
    ns, _ = _run("d = {'a': 1}\nx = d.get('a')\ny = d.get('missing', 7)")
    assert ns["x"] == 1
    assert ns["y"] == 7


def test_iteration_yields_plaintext_keys():
    ns, _ = _run("d = {'a': 1}\nkeys = sorted(k for k in d)")
    assert ns["keys"] == ["a"], "iteration yielded encrypted keys"


def test_copy_access_preserved():
    ns, _ = _run("d = {'a': 1}\ne = dict(d)\nx = e['a']" if False
                 else "d = {'a': 1}\ne = d.copy()\nx = e['a']")
    assert ns["x"] == 1, "copy raised KeyError or returned wrong value"


def test_ineligible_dict_keys_stay_plaintext():
    _, u = _run("d = {'alpha': 1}\nok = 'alpha' in d")
    assert "'alpha'" in u, \
        "ineligible dict was encrypted anyway -- semantics hazard"
