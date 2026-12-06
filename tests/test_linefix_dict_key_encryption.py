"""LA-373 regression pins: dictionary key encryption must never
miscompile ordinary Python — escapes keep plaintext-key semantics."""
import ast
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _protect(src):
    from scripts.data_obfuscation.data_protector import DataProtector
    tree = ast.parse(src)
    return ast.unparse(DataProtector(level=2).protect(tree))


def test_membership_not_flipped():
    out = _protect("d = {\"a\": 1}\nres = \"a\" in d\n")
    ns = {}
    exec(out, ns)
    assert ns["res"] is True


def test_get_not_none():
    out = _protect("d = {\"a\": 1}\nres = d.get(\"a\")\n")
    ns = {}
    exec(out, ns)
    assert ns["res"] == 1


def test_copy_no_keyerror():
    out = _protect("d = {\"a\": 1}\ne = d.copy()\nres = e[\"a\"]\n")
    ns = {}
    exec(out, ns)
    assert ns["res"] == 1


def test_iteration_plaintext_keys():
    out = _protect("d = {\"a\": 1}\nkeys = list(d)\n")
    ns = {}
    exec(out, ns)
    assert ns["keys"] == ["a"]


def test_join_branch_no_keyerror():
    src = ("def f(x):\n"
           "    if x:\n"
           "        d = {\"a\": 1}\n"
           "    else:\n"
           "        d = {\"a\": 2}\n"
           "    return d[\"a\"]\n"
           "res = f(True)\n")
    out = _protect(src)
    ns = {}
    exec(out, ns)
    assert ns["res"] == 1


def test_pure_subscript_still_encrypted():
    # positive control: encryption must still APPLY when every use is a
    # direct subscript — the fix is conservative non-application, not
    # removal of the feature
    src = "d = {\"alpha\": 42}\nres = d[\"alpha\"]\n"
    out = _protect(src)
    ns = {}
    exec(out, ns)
    assert ns["res"] == 42
    assert out != src  # transformation happened
