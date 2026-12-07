"""Tests for Multi-Agent Deception Storylines (Item 71)."""
import ast
import os
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.provenance.poisoner import ProvenancePoisoner
from scripts.provenance.metrics import ProvenanceMetrics
from scripts.provenance.storylines import get_all_storylines, STORYLINES


SIMPLE_SCRIPT = """
def greet(name):
    msg = "hello " + name
    return msg

def main():
    print(greet("world"))

main()
"""


def _parent_map(tree):
    """Identity-keyed child -> parent links for one AST, built exactly once."""
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = node
    return parents


def _innermost_function(node, parents):
    """Return the lexically innermost function containing ``node`` (or None)."""
    while id(node) in parents:
        node = parents[id(node)]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node
    return None


def _storyline_reference_names(node, target_names):
    """Storyline function references represented by this AST node.

    The old scan saw only direct calls of the form ``name()``.  A decoy can
    equally be reached as a first-class value (``alias = target``), through an
    attribute (``obj.target()``), or through the usual dynamic-indirection
    spellings (``getattr``/``globals()[...]``).  This checker is deliberately
    conservative: a same-named attribute is evidence of a cross-storyline
    reference because attribute namespaces in generated decoy code are not
    type-inferable.  Exact membership in the generated storyline vocabulary is
    still required, so ordinary unrelated names do not match.
    """
    refs = set()
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        if node.id in target_names:
            refs.add(node.id)
    elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
        if node.attr in target_names:
            refs.add(node.attr)
    elif isinstance(node, ast.Call):
        func = node.func
        if (isinstance(func, ast.Name) and func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in target_names):
            refs.add(node.args[1].value)
    elif isinstance(node, ast.Subscript):
        value = node.value
        if (isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == "globals"
                and isinstance(node.slice, ast.Constant)
                and node.slice.value in target_names):
            refs.add(node.slice.value)
    return refs


def _cross_storyline_references(tree, sl_funcs):
    """Return cross-storyline references as ``(caller, caller_sl, target, target_sl)``.

    A single parent map makes containment lookup linear in the AST depth rather
    than re-walking the whole tree for every call.  More importantly, the scan
    is a use scan (direct, attribute and dynamic references), not a direct-call
    string match, so laundering a cross-reference through an alias cannot hide
    it from the regression.
    """
    target_owner = {}
    for sl_name, funcs in sl_funcs.items():
        for func_name in funcs:
            target_owner.setdefault(func_name, set()).add(sl_name)
    parents = _parent_map(tree)
    violations = []
    seen = set()
    for node in ast.walk(tree):
        refs = _storyline_reference_names(node, set(target_owner))
        if not refs:
            continue
        caller = _innermost_function(node, parents)
        if caller is None:
            continue
        caller_sl = next(
            (sl for sl, funcs in sl_funcs.items() if caller.name in funcs),
            None,
        )
        if caller_sl is None:
            continue
        for target in sorted(refs):
            for target_sl in sorted(target_owner[target]):
                if target_sl == caller_sl:
                    continue
                key = (caller.name, caller_sl, target, target_sl,
                       getattr(node, "lineno", 0), type(node).__name__)
                if key not in seen:
                    seen.add(key)
                    violations.append(key[:4])
    return violations


def _execute(code: str) -> str:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        f.write(code)
        tmp = f.name
    try:
        result = subprocess.run(
            [sys.executable, tmp], capture_output=True, text=True, timeout=10
        )
        return result.stdout
    finally:
        os.unlink(tmp)


class TestStorylineInjection:
    """
    TestStorylineInjection
    
    Positive test cases for storylineinjection.
    """
    def test_storyline_injection(self):
        tree = ast.parse(SIMPLE_SCRIPT)
        poisoner = ProvenancePoisoner(seed=42)
        tree = poisoner.poison_with_storylines(tree)
        code = ast.unparse(tree)
        for sl in STORYLINES:
            for func_name, _ in sl["functions"]:
                assert func_name in code, f"Expected {func_name} in code from {sl['name']}"

    def test_storyline_independence(self):
        tree = ast.parse(SIMPLE_SCRIPT)
        poisoner = ProvenancePoisoner(seed=42)
        tree = poisoner.poison_with_storylines(tree)
        sl_funcs: dict[str, set[str]] = {
            sl["name"]: {fn for fn, _ in sl["functions"]}
            for sl in STORYLINES
        }
        violations = _cross_storyline_references(tree, sl_funcs)
        assert not violations, (
            "cross-storyline references break the independent-narrative "
            "property: %r" % (violations,))

    def test_storyline_independence_scanner_catches_indirect_references(self):
        """The scanner must see aliases, attributes and dynamic indirection."""
        sl_funcs = {"alpha": {"alpha_worker"}, "beta": {"beta_worker"}}
        hostile = ast.parse('''
def alpha_worker():
    alias = beta_worker
    holder.beta_worker()
    getattr(holder, "beta_worker")()
    globals()["beta_worker"]()
    return alias

def beta_worker():
    return 0
''')
        violations = _cross_storyline_references(hostile, sl_funcs)
        forms = {(caller, target) for caller, _csl, target, _tsl in violations}
        assert ("alpha_worker", "beta_worker") in forms
        # One alias plus the three non-direct spellings are all observed;
        # direct-call-only scanning would report none of them.
        assert len(violations) >= 4, violations

        clean = ast.parse('''
def alpha_worker():
    return alpha_helper()

def alpha_helper():
    return 1

def beta_worker():
    return 0
''')
        sl_funcs["alpha"].add("alpha_helper")
        assert _cross_storyline_references(clean, sl_funcs) == []

    def test_storyline_metrics(self):
        tree = ast.parse(SIMPLE_SCRIPT)
        poisoner = ProvenancePoisoner(seed=42)
        tree = poisoner.poison_with_storylines(tree)
        metrics = ProvenanceMetrics()
        result = metrics.measure_storyline_confusion(tree)
        assert result["distinct_narratives"] >= 1
        assert result["narrative_entropy"] > 0

    def test_storyline_preserves_semantics(self):
        original_stdout = _execute(SIMPLE_SCRIPT)
        tree = ast.parse(SIMPLE_SCRIPT)
        poisoner = ProvenancePoisoner(seed=42)
        tree = poisoner.poison_with_storylines(tree)
        code = ast.unparse(tree)
        obfuscated_stdout = _execute(code)
        assert original_stdout == obfuscated_stdout

    def test_storylines_valid_python(self):
        tree = ast.parse(SIMPLE_SCRIPT)
        poisoner = ProvenancePoisoner(seed=42)
        tree = poisoner.poison_with_storylines(tree)
        code = ast.unparse(tree)
        try:
            ast.parse(code)
        except SyntaxError as e:
            pytest.fail(f"Invalid Python: {e}")

    def test_get_all_storylines(self):
        storylines = get_all_storylines()
        assert len(storylines) == 3
        names = [s["name"] for s in storylines]
        assert "crypto" in names
        assert "license" in names
        assert "telemetry" in names

    def test_storyline_add_storyline_direct(self):
        tree = ast.parse(SIMPLE_SCRIPT)
        poisoner = ProvenancePoisoner(seed=42)
        from scripts.provenance.storylines import get_storyline
        crypto = get_storyline("crypto")
        assert crypto is not None
        tree = poisoner.add_storyline(tree, crypto)
        code = ast.unparse(tree)
        assert "_nx_init_secure_enclave" in code
        assert "HSM not available" in code
