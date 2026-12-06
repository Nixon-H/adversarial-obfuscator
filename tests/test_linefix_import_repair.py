"""LA-670: import repair uses Load-context read semantics.

The pre-fix collected every ast.Name regardless of context -- names
only ever WRITTEN counted as uses requiring imports, resurrecting
imports for names the module binds itself.  Now: Load-context reads
only, minus names bound by defs/classes/comprehensions.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_writes_only_not_uses():
    from scripts.lint.repair_removed_imports import used_names
    assert "x" not in used_names(ast.parse("x = 5\nx = 6")), \
        "writes-only names must not resurrect imports -- that was LA-670"


def test_reads_are_uses():
    from scripts.lint.repair_removed_imports import used_names
    assert "print" in used_names(ast.parse("x = 5\nprint(x)"))
    assert "helper" in used_names(ast.parse("helper = lambda: 1\ny = helper"))


def test_def_names_not_import_uses():
    from scripts.lint.repair_removed_imports import used_names
    u = used_names(ast.parse("def myfunc():\n    pass"))
    assert "myfunc" not in u, "a def binds its own name -- never an import use"


def test_load_context_required():
    src = open(ROOT + "/scripts/lint/repair_removed_imports.py", encoding="utf-8").read()
    assert "isinstance(node.ctx, ast.Load)" in src
