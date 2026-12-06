"""LA-334 regression pins: lowering parity must compare post-mutation
receiver state, not just the (usually None) return value."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

LP = os.path.join(os.path.dirname(__file__), "..", "scripts", "benchmark",
                  "lowering_perf.py")


def test_mcell_exists():
    src = open(LP).read()
    assert "def _mcell(receiver, op):" in src
    assert "return op(receiver), receiver" in src


def test_mutating_cases_use_mcell():
    src = open(LP).read()
    # the mutating families must be mutation-observing
    for name in ("append", "extend", "insert", "remove", "clear",
                 "sort", "reverse", "setdefault", "update", "add",
                 "discard", "pop"):
        assert "_mcell" in src
    # raw mutating shapes are gone
    assert "lambda: [1].append(2)" not in src
    assert "lambda: {}.update(" not in src
    assert "lambda: set().add(1)" not in src


def test_mutation_detectable_behavioral():
    from scripts.benchmark.lowering_perf import _mcell
    correct = _mcell([1], lambda l: l.append(2))
    dropped = _mcell([1], lambda l: None)
    assert correct != dropped  # mutation dropping is now visible
    assert correct == _mcell([1], lambda l: l.append(2))


def test_helper_inside_cases_scope():
    from scripts.benchmark.lowering_perf import _cases
    # the case registry builds without NameError
    cases = _cases()
    assert len(cases) > 50
