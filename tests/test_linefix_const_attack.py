"""LA-968/969 regression pins: constant-profile semantics honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la968_profile_semantics_declared():
    from scripts.transfer.const_attack import extract
    r = extract("def f():\n    return 42\n")
    assert r["ok"]
    assert r["profile_semantics"] == "compiler_constant_pool_proxy_not_pure_literal_set"
    assert "version_dependence" in r


def test_la968_exclusion_rules_visible():
    from scripts.transfer.const_attack import extract
    r = extract("def f():\n    return 42\n")
    rules = r["exclusion_rules_visible"]
    assert rules["underscore_prefixed_strings_excluded"] is True
    assert rules["bools_excluded_by_design"] is True


def test_la969_qualname_suppression_counted():
    from scripts.transfer.const_attack import extract
    r = extract("def outer():\n    def inner():\n        return 1\n    return inner\n")
    assert "qualname_suppressed_count" in r
    assert isinstance(r["qualname_suppressed_count"], int)


def test_la969_genuine_literals_survive():
    from scripts.transfer.const_attack import extract
    r = extract("def foo():\n    return \"bar\"\n")
    assert ("s", "bar") in r["values"]


def test_la968_extraction_still_functional():
    from scripts.transfer.const_attack import extract
    r = extract("x = 42\ny = \"hello\"\n")
    assert r["ok"] and r["n"] > 0
