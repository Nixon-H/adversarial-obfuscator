"""LA-1527 pins: anti-REA equivalence does not strip output whitespace."""

import ast
import inspect
from pathlib import Path

from tests.test_anti_rea import SOURCE, _run
from obfuscator.anti_rea import inject


def test_run_helper_preserves_stdout_exactly():
    source = inspect.getsource(_run)
    assert ".strip()" not in source
    assert _run(SOURCE) == "5\n"


def test_whitespace_mutated_payload_is_visible_to_equivalence():
    mutated = SOURCE.replace("print(add(2, 3))", 'print(add(2, 3), end="")')
    assert _run(mutated) == "5"
    assert _run(mutated) != _run(SOURCE)


def test_injected_payload_still_matches_exact_unstripped_output():
    out, _stats = inject(SOURCE, "balanced", 42)
    assert _run(out) == _run(SOURCE)


def test_no_stripped_comparison_remains_in_anti_rea_suite():
    tree = ast.parse(Path("tests/test_anti_rea.py").read_text(encoding="utf-8"))
    helper = [node for node in tree.body if isinstance(node, ast.FunctionDef)
              and node.name == "_run"]
    assert len(helper) == 1
    assert not any(isinstance(node, ast.Attribute) and node.attr == "strip"
                   for node in ast.walk(helper[0]))
