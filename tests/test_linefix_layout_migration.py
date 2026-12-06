"""LA-374 regression pins: runtime layout switching must actually occur —
mid-body, reachable, and behavior-preserving through correct migration."""
import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.data_obfuscation.data_protector import DataProtector  # noqa: E402

SRC = """
def compute(a, b):
    key = a + b
    acc = key * 2
    acc = acc + key
    acc = acc - 1
    return acc
"""


def _plain(a, b):
    key = a + b
    acc = key * 2
    acc = acc + key
    acc = acc - 1
    return acc


def _protect(src, level=2):
    return ast.unparse(DataProtector(level=level, seed=b"lay-test").protect(ast.parse(src)))


def test_behavior_preserved_across_inputs():
    code = _protect(SRC)
    ns = {}
    exec(compile(code, "<p>", "exec"), ns)
    for a, b in ((3, 4), (0, 0), (-7, 2), (100, -50), (1, 1)):
        assert ns["compute"](a, b) == _plain(a, b), (a, b)


def test_switch_is_reachable_before_return():
    """Core witness: the layout flip must appear BEFORE the function's
    return statement, not appended dead after it."""
    code = _protect(SRC)
    tree = ast.parse(code)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
              and n.name == "compute")
    positions = []
    for idx, stmt in enumerate(fn.body):
        text = ast.unparse(stmt)
        if "return" in text:
            positions.append(("return", idx))
        # the layout flip: <lyt> = 1 as a plain assignment
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant) \
                and stmt.value.value == 1 and isinstance(stmt.targets[0], ast.Name):
            positions.append(("layout_flip", idx))
    kinds = [k for k, _ in positions]
    assert "layout_flip" in kinds, "no layout flip emitted at all"
    flip_idx = next(i for k, i in positions if k == "layout_flip")
    ret_idx = next((i for k, i in positions if k == "return"), len(fn.body))
    assert flip_idx < ret_idx, (
        "layout flip at %d is not before the return at %d — dead again"
        % (flip_idx, ret_idx))


def test_migration_accompanies_switch():
    """A bare `layout = 1` without migration would corrupt data: the
    emitted body must snapshot and copy slots into the new layout before
    flipping the index."""
    code = _protect(SRC)
    tree = ast.parse(code)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
              and n.name == "compute")
    flip_idx = None
    snapshot_found = False
    copy_count = 0
    for idx, stmt in enumerate(fn.body):
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant) \
                and stmt.value.value == 1 and isinstance(stmt.targets[0], ast.Name):
            flip_idx = idx
            continue
        if flip_idx is None:
            # before the flip: look for the snapshot list assignment and
            # per-slot copies
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.List):
                snapshot_found = True
            if isinstance(stmt, ast.Assign) \
                    and isinstance(stmt.targets[0], ast.Subscript):
                copy_count += 1
    assert flip_idx is not None
    assert snapshot_found, "no migration snapshot before the layout flip"
    assert copy_count >= 2, "insufficient slot migration copies: %d" % copy_count


def test_early_return_function_still_correct():
    """Functions with conditional early returns: migration mid-body must
    not corrupt either path."""
    src = """
def sign(x):
    acc = x * 2
    if acc > 10:
        return acc
    acc = acc + 5
    return acc
"""
    def plain(x):
        acc = x * 2
        if acc > 10:
            return acc
        acc = acc + 5
        return acc
    code = _protect(src)
    ns = {}
    exec(compile(code, "<p>", "exec"), ns)
    for x in (0, 3, 6, 100, -5):
        assert ns["sign"](x) == plain(x), x
