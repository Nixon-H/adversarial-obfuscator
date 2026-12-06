"""LA-1044: flow entanglement is deterministic, not semantic-breaking.

EntangledState defaulted to os.urandom(16), making guarded control flow
nondeterministic across runs of the same program on the same input --
semantic-changing transformation, not obfuscation.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_default_state_deterministic():
    from scripts.whitebox.flow_entangle import EntangledState
    assert EntangledState().state == EntangledState().state, \
        "urandom-defaulted state made semantics nondeterministic (LA-1044)"


def test_no_urandom_default():
    src = open(ROOT + "/scripts/whitebox/flow_entangle.py", encoding="utf-8").read()
    init = src[src.index("def __init__"):src.index("def __init__") + 400]
    assert "os.urandom" not in init


def test_positive_control_equivalence_contract_documented():
    src = open(ROOT + "/scripts/whitebox/flow_entangle.py", encoding="utf-8").read()
    assert "semantically equivalent" in src and "HOW" in src, \
        "the branch-equivalence contract must be explicit"
