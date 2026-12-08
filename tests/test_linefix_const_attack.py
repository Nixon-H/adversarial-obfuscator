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


def test_la970_environment_provenance_and_cross_environment_gate():
    from scripts.transfer import const_attack as K
    src = "def f():\n    return (10, 20, 'aa')\n"
    a = K.extract(src)
    b = K.extract(src)
    assert a["environment"]["profile_format"] == K.CONST_PROFILE_FORMAT
    assert a["environment"]["compile_optimize"] == 0
    assert a["uncertainty_reporting"]["cross_version_comparisons_valid"] is False
    foreign = K.extract(src)
    foreign["environment"] = dict(foreign["environment"], bytecode_magic_hex="00")
    assert K.profiles_compatible(a, foreign) is False
    assert K.score(a, foreign) == (None, 0, 0)


def test_la971_independent_validation_and_self_score_not_gate():
    from scripts.transfer import const_attack as K
    src = "def f():\n    return (10, 20, 'aa')\n"
    validation = K.independent_literal_validation(src)
    assert validation["ok"] is True
    assert validation["method"] == "independent-ast-cross-check"
    assert "ast_literals_missing_from_compiler_count" in validation
    s, total, hits, status = K.self_score(src)
    assert s == 1.0
    assert status == "tautological-self-comparison-not-validation"
