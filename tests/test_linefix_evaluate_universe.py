"""LA-994: evaluator/attacker candidate-universe consistency.

Evaluators excluded underscore-prefixed names while AccumulatingAttack
probes every types.FunctionType binding -- inconsistent universes, and
obfuscation underscore-renames made targets vanish from measurement
while remaining attacker hits.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)

CODE = ("def public(x):\n"
        "    return x + 1\n"
        "_nx_hidden = public\n"
        "def _nx_renamed(x):\n"
        "    return x * 2\n")


def test_underscore_renamed_targets_visible_blind():
    from scripts.transfer.evaluate_blind import _candidates
    c = _candidates(CODE, 1)
    assert "_nx_renamed" in c, "targets vanishing under rename was LA-994"


def test_underscore_renamed_targets_visible_external():
    from scripts.transfer.evaluate_external import _candidates
    c = _candidates(CODE, 1)
    assert "_nx_renamed" in c


def test_aliases_dedup_to_public_name():
    from scripts.transfer.evaluate_blind import _candidates
    c = _candidates(CODE, 1)
    assert "public" in c and "_nx_hidden" not in c, \
        "aliases must dedup to the canonical public name"
    assert len(c) == 2, "exactly the two real implementations"


def test_positive_control_universe_matches_attacker_type():
    src = open(ROOT + "/scripts/transfer/evaluate_blind.py", encoding="utf-8").read()
    assert "isinstance(v, _t.FunctionType)" in src, \
        "evaluator universe must be the attacker FunctionType universe"
