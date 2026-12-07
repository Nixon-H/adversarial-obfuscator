"""LA-833/834 regression pins: bypass reproducer honesty."""
import sys

sys.path.insert(0, ".")


def test_la834_ast_located_edits():
    src = open("scripts/reproduce_bypass.py").read()
    assert "ast" in src and "_ast.parse" in src
    assert "AST-located" in src


def test_la833_scrubbed_environment():
    src = open("scripts/reproduce_bypass.py").read()
    assert "scrubbed" in src
    assert "full inherited environment" in src.lower() or "FULL inherited" in src


def test_la833_cleanup_registered():
    src = open("scripts/reproduce_bypass.py").read()
    assert "atexit" in src and "rmtree" in src


def test_la834_retest_ast_variants():
    src = open("scripts/retest_bypass.py").read()
    assert "NodeTransformer" in src
    assert "re.compile" not in src.split('VARIANTS = (')[1][:200]


def test_la833_retest_scrubbed():
    src = open("scripts/retest_bypass.py").read()
    assert "scrubbed" in src
    assert "rmtree" in src
