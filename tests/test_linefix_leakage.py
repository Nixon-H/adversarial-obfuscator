"""LA-654: leakage comparison must not depend on name survival.

The pre-fix matched functions ONLY by name -- when obfuscation actually
renamed functions, nothing compared, and zero-comparison fed the
similarity math as zero-similarity: leakage read artificially LOW
precisely when protection worked.  Now: positional fallback for equal
counts, honestly inconclusive for count mismatches, reweighted scoring.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


class _F:
    def __init__(self, name):
        self.name = name


class _IR:
    def __init__(self, funcs):
        self.functions = funcs


def test_positional_fallback_on_full_rename():
    from scripts.leakage.analyzers import _match_functions
    orig = _IR([_F("alpha"), _F("beta")])
    obf = _IR([_F("f0"), _F("f1")])
    pairs, basis = _match_functions(orig, obf)
    assert basis == "positional"
    assert len(pairs) == 2
    assert pairs[0][0].name == "alpha" and pairs[0][1].name == "f0"


def test_count_mismatch_inconclusive_not_fake():
    from scripts.leakage.analyzers import _match_functions
    orig = _IR([_F("alpha")])
    obf = _IR([_F("f0"), _F("f1"), _F("f2")])
    pairs, basis = _match_functions(orig, obf)
    assert basis == "inconclusive_count_mismatch", \
        "unequal counts must be honestly inconclusive, never fake correspondence"
    assert len(pairs) == 0


def test_name_keyed_when_names_survive():
    from scripts.leakage.analyzers import _match_functions
    orig = _IR([_F("alpha")])
    obf = _IR([_F("alpha")])
    pairs, basis = _match_functions(orig, obf)
    assert basis == "name_keyed" and len(pairs) == 1


def test_reweighting_present():
    src = open(ROOT + "/scripts/leakage/analyzers.py", encoding="utf-8").read()
    assert "sig_inconclusive" in src
    assert "/ 0.7" in src, "inconclusive components must reweight, not fake-zero"
