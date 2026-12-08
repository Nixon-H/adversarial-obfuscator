"""LA-994 regression pins: evaluator/attacker candidate-universe consistency.

Evaluators excluded underscore-prefixed names while AccumulatingAttack
probes every types.FunctionType binding -- inconsistent universes, and
obfuscation underscore-renames made targets vanish from measurement
while remaining attacker hits.

LA-989/990/993 superseded the per-evaluator copies with one shared
construction: scripts.transfer.candidate_universe.enumerate_universe is the
single universe builder both sides use, so the universes cannot drift apart
again.  These pins verify the shared construction carries the LA-994
contract and that both consumers actually use it.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)

CODE = ("def public(x):\n"
        "    return x + 1\n"
        "_nx_hidden = public\n"
        "def _nx_renamed(x):\n"
        "    return x * 2\n")


def _universe(code):
    from scripts.transfer.candidate_universe import enumerate_universe
    ns = {}
    exec(compile(code, "<t>", "exec"), ns)
    return enumerate_universe(code, ns)


def test_underscore_renamed_targets_visible():
    uni = _universe(CODE)
    assert "_nx_renamed" in uni["candidates"], \
        "targets vanishing under rename was LA-994"


def test_aliases_dedup_to_public_name():
    uni = _universe(CODE)
    assert "public" in uni["candidates"] and "_nx_hidden" not in uni["candidates"], \
        "aliases must dedup to the canonical public name"
    assert len(uni["candidates"]) == 2, "exactly the two real implementations"


def test_attacker_uses_shared_construction():
    src = open(ROOT + "/scripts/transfer/accumulating_attack.py", encoding="utf-8").read()
    assert "enumerate_universe" in src, \
        "the attacker must use the shared universe construction"


def test_evaluator_uses_shared_construction():
    src = open(ROOT + "/scripts/transfer/isolated_eval.py", encoding="utf-8").read()
    assert "enumerate_universe" in src, \
        "the evaluator boundary must use the shared universe construction"


def test_universe_types_are_functions():
    uni = _universe(CODE)
    import types
    assert all(isinstance(fn, types.FunctionType) for fn in uni["candidates"].values())
