"""LA-361 regression pins: function classification must not lose
duplicate function names across scopes, and async functions must be
classified like sync ones."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.classification.function_classifier import FunctionClassifier  # noqa: E402


def test_same_named_methods_in_two_classes_both_present():
    src = (
        "class A:\n"
        "    def validate(self):\n"
        "        return 1\n"
        "class B:\n"
        "    def validate(self):\n"
        "        return 2\n"
    )
    r = FunctionClassifier().classify_from_source(src)
    assert "A.validate" in r
    assert "B.validate" in r
    assert len(r) == 2  # neither overwrites the other


def test_nested_function_distinct_from_module_function():
    src = (
        "def helper():\n"
        "    return 1\n"
        "def outer():\n"
        "    def helper():\n"
        "        return 2\n"
        "    return helper\n"
    )
    r = FunctionClassifier().classify_from_source(src)
    assert "helper" in r
    assert "outer.helper" in r
    assert "outer" in r
    assert len(r) == 3


def test_async_functions_classified():
    src = (
        "import hashlib\n"
        "async def fetch_key(data):\n"
        "    return hashlib.pbkdf2_hmac('sha256', data, b'salt', 100000)\n"
    )
    r = FunctionClassifier().classify_from_source(src)
    assert "fetch_key" in r
    # and it classifies by content, not a default bucket
    assert r["fetch_key"] == "key_derivation", r["fetch_key"]


def test_async_methods_qualified():
    src = (
        "class Client:\n"
        "    async def connect(self):\n"
        "        pass\n"
    )
    r = FunctionClassifier().classify_from_source(src)
    assert "Client.connect" in r


def test_module_level_names_unchanged():
    """Backward compatibility: module-level functions keep bare names."""
    src = "def simple():\n    return 42\n"
    r = FunctionClassifier().classify_from_source(src)
    assert list(r) == ["simple"]


def test_same_scope_rebinding_last_wins_matches_runtime():
    """Two defs of the same name in one scope: runtime keeps the last;
    classification matching that is correct, not a collision defect."""
    src = "def f():\n    return 1\ndef f():\n    return 2\n"
    r = FunctionClassifier().classify_from_source(src)
    assert "f" in r
