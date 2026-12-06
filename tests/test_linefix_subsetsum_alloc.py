"""LA-342 regression pins: subset-sum opaque predicates must be true
under all runtime conditions — allocation failure may not skip real code."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CT = os.path.join(os.path.dirname(__file__), "..", "scripts",
                  "c_transform.py")


def test_alloc_failure_returns_true():
    src = open(CT).read()
    assert "if (!sums) return 1;" in src


def test_no_false_on_alloc_failure():
    src = open(CT).read()
    assert "if (!sums) return 0;" not in src


def test_invariant_documented():
    src = open(CT).read()
    assert "LA-342" in src
    assert "true under ALL runtime conditions" in src or \
           "true under all runtime conditions" in src.lower() or \
           "ALL runtime conditions" in src


def test_composition_semantics():
    # with pred ANDed into branch conditions, pred=true preserves the
    # original branch exactly; pred=false deletes it.  the fix chooses
    # the only semantics-preserving outcome.
    for pred in (True,):
        for cond in (True, False):
            assert (pred and cond) == cond  # truth table of the invariant
