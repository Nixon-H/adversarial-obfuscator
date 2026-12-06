"""LA-665/LA-668: lint tooling correctness.

LA-665: import errors were printed but never affected the exit code --
modules that failed to import were never linted yet the check passed.
LA-668: only root-level calls were preserved in unused-local cleanup;
calls nested in arithmetic/containers were deleted with the binding,
silently removing real side effects.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_import_errors_fail_closed():
    src = open(ROOT + "/scripts/lint/check_undefined_globals.py", encoding="utf-8").read()
    assert "1 if (problems or import_errors) else 0" in src, \
        "unlinted modules must fail the check -- vacuous pass is forbidden"


def test_nested_calls_preserved():
    from scripts.lint.clean_unused_locals import has_side_effect
    assert has_side_effect(ast.parse("foo() + 1", mode="eval").body)
    assert has_side_effect(ast.parse("[bar()]", mode="eval").body)
    assert has_side_effect(ast.parse("{'k': baz()}", mode="eval").body)


def test_pure_expressions_not_side_effecting():
    from scripts.lint.clean_unused_locals import has_side_effect
    assert not has_side_effect(ast.parse("x + 1", mode="eval").body)
    assert not has_side_effect(ast.parse("(1, 2, 3)", mode="eval").body)
    assert not has_side_effect(ast.parse("a or b", mode="eval").body)


def test_deep_check_wired_into_edits():
    src = open(ROOT + "/scripts/lint/clean_unused_locals.py", encoding="utf-8").read()
    assert "if has_side_effect(node.value):" in src


def test_checker_still_passes_clean_repo():
    """Positive control: the real tree must lint clean end-to-end."""
    import subprocess
    r = subprocess.run(
        [sys.executable, ROOT + "/scripts/lint/check_undefined_globals.py"],
        capture_output=True, timeout=120, cwd=ROOT)
    assert r.returncode == 0, \
        "the clean tree must still pass -- fail-closed must not false-positive"
